"""Fixtures for the Drizzle database reference collector."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from automation.collectors._db_migrations import apply_migrations
from automation.collectors._db_routes import MODULE_ROOT, sql_operation_tables, trace_routes
from automation.collectors.db_schema import (
    cross_check, migration_mentions, parse_tables, rebuild_reverse_references, view_base_tables,
)
from automation.collectors.db_schema_docs import (
    cross_schema_counts, cross_schema_diagram, edge_label, erd_groups, erd_lines, erd_sections, slug_link,
    render,
)
from automation.collectors.glossary import write_or_check


FINDINGS_MODULE = MODULE_ROOT + "findings/"
SCHEMA = "apps/platform-api/src/db/schema/"
SERVER = "apps/platform-api/src/server.ts"
# Keep fixture registration and query line offsets tied to the embedded source.
DB = "import { drizzle } from 'drizzle-orm/node-postgres'; import { sql } from 'drizzle-orm'; const db = drizzle({}); "


def mounted(module, plugin, options="{}", imports="", *, before="", after=""):
    return {SERVER: f"""
import Fastify from 'fastify';
import {{ drizzle }} from 'drizzle-orm/node-postgres';
import {{ {plugin} }} from './{module}.js';
{imports}
export function buildServer() {{
  const app = Fastify();
  const db = drizzle({{}});
  {before}
  app.register({plugin}, {options});
  {after}
}}
"""}


PARENT = """\
export const app = pgSchema('app');
export const people = app.table('people', {
    id: uuid('person_id').primaryKey().defaultRandom(),
    ref: text('legacy_ref').unique(),
    tags: text('tags').array().notNull().default(sql`'{}'::text[]`),
    payload: jsonb('payload').$type<Record<string, unknown>>().default(makeDefault(1, 2)),
    createdAt: timestamp('created_at', { withTimezone: true }).defaultNow(),
    createdDay: timestamp('created_day', { mode: 'string' }),
    sequence: bigint('sequence', { mode: 'number' }).generatedAlwaysAsIdentity(),
});
"""
CHILD = """\
import { app as importedSchema, people as parent } from './parent.js';
const childSchema = pgSchema('child');
const extras = importedSchema.table('extras', {});
export const items = childSchema.table('items', {
    key: uuid('key'),
    parent: uuid('parent_id').notNull().references((): AnyPgColumn => parent.id, { onDelete: 'cascade' }),
    prev: uuid('prev_id').references(() => items.key),
    flag: boolean('flag').default(false),
    ...buildExtraColumns(),
}, (t) => ({
    pk: primaryKey({columns: [t.key, t.parent]}),
    unique: unique('unique_key').on(t.parent, t.prev),
    fk: foreignKey({columns: [t.parent, t.key], foreignColumns: [parent.id, parent.ref]}).onDelete('restrict'),
    self: foreignKey({columns: [t.key], foreignColumns: [t.prev]}),
    idx: index('idx').on(t.parent.desc(), t.prev).where(sql`${t.prev} IS NOT NULL`),
    ux: uniqueIndex('ux').on(t.prev),
    check: check('check', sql`${t.prev} <> 'x, y }'`),
    unknown: helperConstraint(t),
}));
const arrayStyle = childSchema.table('array_style', { id: uuid('id') },
    t => [index('by_id').on(t.id)]);
const withHelpers = childSchema.table('helpers', sharedColumns(), makeConstraints);
const unresolved = childSchema.table('unresolved', {
    parent: uuid('parent_id').references(() => external.id),
    unknown: helperColumn('mystery'),
    v: vector('v'),
});
const decoy = "const fake = pgSchema('not_real')";
"""


class DatabaseInventoryTests(unittest.TestCase):
    def test_totals_cite_the_schema_exports_and_migration_journal(self):
        revision = "a" * 40
        repository = "hjung3113/analytics-platform"
        catalog = dict(repository=repository, revision=revision, schemas=["example"],
                       tables={"example.widget": {"schema": "example", "foreign_keys": []}},
                       migrations=["0000_widgets.sql"])
        sources = [
            dict(ref="database-01", path="apps/platform-api/docs/04-database-and-migrations.md"),
            dict(ref="database-02", path=SCHEMA + "core.ts"),
            dict(ref="database-inventory-schema", path=SCHEMA + "index.ts", start_line=9, end_line=30),
            dict(ref="database-inventory-migrations", path="apps/platform-api/migrations/meta/_journal.json",
                 start_line=6, end_line=1026),
        ]
        bundle = dict(repository=repository, revision=revision, sources=[
            dict(row, kind="git", repository=repository, revision=revision) for row in sources
        ])

        overview = render(catalog, bundle)["index.mdx"]
        totals = next(line for line in overview.splitlines() if line.startswith("스키마 1개 · 테이블 1개"))
        self.assertTrue(totals.startswith("스키마 1개 · 테이블 1개 · SQL 마이그레이션 1개"))
        self.assertIn(f'path="{SCHEMA}index.ts" lines="L9-L30"', totals)
        self.assertIn('path="apps/platform-api/migrations/meta/_journal.json" lines="L6-L1026"', totals)


class DatabaseVarcharTests(unittest.TestCase):
    def parse_column(self, declaration):
        _, tables = parse_tables({
            SCHEMA + "share-snapshots.ts": (
                "const platform = pgSchema('platform');\n"
                f"const snapshots = platform.table('share_snapshots', {{ id: {declaration} }});\n"
            ),
        })
        return tables

    def test_varchar_with_length(self):
        table = self.parse_column("varchar('id', { length: 16 })")["platform.share_snapshots"]
        self.assertEqual([(c["name"], c["type"]) for c in table["columns"]], [("id", "varchar(16)")])
        self.assertEqual(table["unparsed"], [])

    def test_varchar_without_length(self):
        table = self.parse_column("varchar('id')")["platform.share_snapshots"]
        self.assertEqual([(c["name"], c["type"]) for c in table["columns"]], [("id", "varchar")])
        self.assertEqual(table["unparsed"], [])

    def test_varchar_primary_key_is_recorded_and_not_nullable(self):
        table = self.parse_column("varchar('id', { length: 16 }).primaryKey()")["platform.share_snapshots"]
        self.assertEqual([(c["kind"], c["columns"]) for c in table["constraints"]], [("primary_key", ["id"])])
        self.assertTrue(table["columns"][0]["not_null"])

    def test_varchar_primary_key_matches_sql_definition(self):
        tables = self.parse_column("varchar('id', { length: 16 }).primaryKey()")
        apply_migrations(tables, {
            "0144_platform_share_snapshots.sql": (
                'CREATE TABLE "platform"."share_snapshots" (\n'
                '    "id" varchar(16) PRIMARY KEY NOT NULL\n'
                ');'
            ),
        })
        sql_gaps = [row["raw"] for row in tables["platform.share_snapshots"]["unparsed"]
                    if row["kind"] == "migration_ddl"]
        self.assertEqual(sql_gaps, [])


    def test_varchar_unnamed_and_empty_name_overloads(self):
        for arguments, expected in (
            ("", "varchar"),
            ("{ length: 16 }", "varchar(16)"),
            ("{ 'length': 16 } as const", "varchar(16)"),
            ("undefined", "varchar"),
            ("''", "varchar"),
            ("'', { length: 16 }", "varchar(16)"),
        ):
            with self.subTest(arguments=arguments):
                table = self.parse_column(f"varchar({arguments}).primaryKey()")["platform.share_snapshots"]
                self.assertEqual([(c["name"], c["type"]) for c in table["columns"]], [("id", expected)])
                self.assertEqual(table["constraints"][0]["columns"], ["id"])
                self.assertEqual(table["unparsed"], [])

    def test_varchar_literal_options_and_unknown_types(self):
        for arguments, expected in (
            ("'snapshot_id', { length: 16 } as const", "varchar(16)"),
            ("'snapshot_id', {} as const", "varchar"),
            ("'snapshot_id', undefined", "varchar"),
            ("'snapshot_id', { enum: ['a', 'b'] }", "varchar"),
            ("'snapshot_id', { enum: values } as const", "varchar"),
            ("'snapshot_id', { enum }", "varchar"),
            ("'snapshot_id', { length: 16 } ?? options", None),
            ("'snapshot_id', options", None),
            ("'snapshot_id', { length: size }", None),
            ("'snapshot_id', { length }", None),
            ("'snapshot_id', { ...options }", None),
            ("'snapshot_id', { length: '16' }", None),
        ):
            with self.subTest(arguments=arguments):
                table = self.parse_column(f"varchar({arguments}).primaryKey()")["platform.share_snapshots"]
                self.assertEqual([(c["name"], c["type"]) for c in table["columns"]], [("snapshot_id", expected)])
                self.assertEqual(table["constraints"][0]["columns"], ["snapshot_id"])
                self.assertEqual([gap["kind"] for gap in table["unparsed"]], ["column_type"] if expected is None else [])

    def test_timestamp_distinguishes_const_objects_from_partial_expressions(self):
        for options, expected in (
            ("{ withTimezone: true } as const", "timestamp with time zone"),
            ("{ withTimezone: false } as const", "timestamp"),
            ("{} as const", "timestamp"),
            ("{ withTimezone: true } ?? options", None),
            ("{ withTimezone: true, ...options }", None),
        ):
            with self.subTest(options=options):
                table = self.parse_column(f"timestamp('id', {options}).primaryKey()")["platform.share_snapshots"]
                self.assertEqual(table["columns"][0]["type"], expected)
                self.assertEqual(table["constraints"][0]["columns"], ["id"])
                self.assertEqual([gap["kind"] for gap in table["unparsed"]], ["column_type"] if expected is None else [])

    def test_grouped_column_options_preserve_type_and_primary_key(self):
        for declaration, name, expected, gap in (
            ("varchar((({ length: 16 } as const)))", "id", "varchar(16)", None),
            ("varchar('snapshot_id', ( /* options */ { length: 16 }))", "snapshot_id", "varchar(16)", None),
            ("timestamp('id', ({ withTimezone: true } as const))", "id", "timestamp with time zone", None),
            ("varchar(('id' ? { length: 16 } : options))", None, None, "column"),
            ("varchar('snapshot_id', ({ length: 16 }) ?? options)", "snapshot_id", None, "column_type"),
            ("timestamp('id', ({ withTimezone: true, ...options }))", "id", None, "column_type"),
        ):
            with self.subTest(declaration=declaration):
                table = self.parse_column(f"{declaration}.primaryKey()")["platform.share_snapshots"]
                self.assertEqual([(c["name"], c["type"]) for c in table["columns"]],
                                 [(name, expected)] if name else [])
                self.assertEqual([(c["kind"], c["columns"]) for c in table["constraints"]],
                                 [("primary_key", [name])] if name else [])
                self.assertEqual([entry["kind"] for entry in table["unparsed"]], [gap] if gap else [])

    def test_varchar_sql_typmod_alias_spacing_and_exact_length(self):
        for sql_type, expected in (
            ("VARCHAR ( 16 )", []),
            ("character  varying ( 16 )", []),
            ("character varying ( 17 )", ["migration_ddl"]),
            ("character varying", ["migration_ddl"]),
        ):
            with self.subTest(sql_type=sql_type):
                tables = self.parse_column("varchar('id', { length: 16 }).primaryKey()")
                apply_migrations(tables, {
                    "0144_platform_share_snapshots.sql": (
                        f'CREATE TABLE platform.share_snapshots (id {sql_type} PRIMARY KEY NOT NULL);'
                    ),
                })
                self.assertEqual([gap["kind"] for gap in tables["platform.share_snapshots"]["unparsed"]], expected)


class DatabaseSchemaTests(unittest.TestCase):
    def setUp(self):
        self.schemas, self.tables = parse_tables({
            SCHEMA + "parent.ts": PARENT,
            SCHEMA + "child.ts": CHILD,
        })

    def test_columns_lists_and_explicit_defaults(self):
        self.assertEqual(self.schemas, ["app", "child"])
        self.assertIn("app.extras", self.tables)
        table = self.tables["app.people"]
        columns = {column["name"]: column for column in table["columns"]}
        self.assertEqual(columns["person_id"]["default"], {"kind": "builder", "raw": ".defaultRandom()"})
        self.assertTrue(columns["person_id"]["not_null"])
        self.assertFalse(columns["legacy_ref"]["not_null"])
        self.assertEqual(columns["tags"]["type"], "text[]")
        self.assertEqual(columns["tags"]["default"]["raw"], "sql`'{}'::text[]`")
        self.assertEqual(columns["payload"]["default"], {"kind": "expression", "raw": "makeDefault(1, 2)"})
        self.assertEqual(columns["created_at"]["type"], "timestamp with time zone")
        self.assertEqual(columns["created_at"]["default"]["raw"], ".defaultNow()")
        self.assertEqual(columns["created_day"]["type"], "timestamp")
        self.assertTrue(columns["sequence"]["not_null"])
        self.assertEqual(columns["sequence"]["default"]["kind"], "identity")
        self.assertEqual(self.tables["child.items"]["columns"][-1]["default"], {"kind": "literal", "raw": "false"})
        self.assertEqual([(row["kind"], row["columns"]) for row in table["constraints"]],
                         [("primary_key", ["person_id"]), ("unique", ["legacy_ref"])])

    def test_constraints_qualified_targets_and_reverse_references(self):
        items = self.tables["child.items"]
        constraints = {entry.get("name", entry["kind"]): entry for entry in items["constraints"]}
        self.assertEqual(constraints["primary_key"]["columns"], ["key", "parent_id"])
        self.assertTrue(items["columns"][0]["not_null"])
        self.assertEqual(constraints["unique_key"]["columns"], ["parent_id", "prev_id"])
        self.assertEqual(constraints["ux"]["kind"], "unique_index")
        self.assertEqual(constraints["ux"]["columns"], ["prev_id"])
        self.assertEqual(constraints["idx"]["keys"], ["t.parent.desc()", "t.prev"])
        self.assertEqual(constraints["idx"]["predicate"], "sql`${t.prev} IS NOT NULL`")
        self.assertEqual(constraints["check"]["expression"], "sql`${t.prev} <> 'x, y }'`")
        self.assertEqual(self.tables["child.array_style"]["constraints"][0]["columns"], ["id"])
        fks = items["foreign_keys"]
        self.assertEqual([(fk["target_table"], fk["target_columns"], fk["on_delete"]) for fk in fks], [
            ("app.people", ["person_id"], "cascade"), ("child.items", ["key"], None),
            ("app.people", ["person_id", "legacy_ref"], "restrict"), ("child.items", ["prev_id"], None),
        ])
        self.assertEqual([fk["source_table"] for fk in self.tables["app.people"]["referenced_by"]],
                         ["child.items", "child.items"])
        counts = cross_schema_counts({"tables": self.tables})
        self.assertIn('child["child"] -->|2| app["app"]', "\n".join(cross_schema_diagram(counts, self.schemas)))

    def test_unparsed_snippets_have_locations_and_do_not_create_relationships(self):
        problems = [row for table in self.tables.values() for row in table["unparsed"]]
        self.assertEqual({row["kind"] for row in problems},
                         {"table_columns", "table_constraints", "column", "column_type", "constraint", "foreign_key_target"})
        for row in problems:
            lines = CHILD.splitlines()[row["line"] - 1:row["end_line"]]
            self.assertEqual(row["path"], SCHEMA + "child.ts")
            self.assertIn(row["raw"], "\n".join(lines))
        self.assertEqual(self.tables["child.unresolved"]["foreign_keys"], [])

    def test_migrations_match_qualified_names_and_ignore_comments_and_strings(self):
        sql = """\
        -- app.fake
        /* app.nested /* app.ignored */ */
        ALTER TABLE "app" . "people" ADD CONSTRAINT foo REFERENCES CHILD.ITEMS (key);
        SELECT 'app.decoy', "app.false_positive";
        CREATE FUNCTION foo() RETURNS integer LANGUAGE sql AS $$ SELECT id FROM app.more $$;
        DO $block$ BEGIN ALTER TABLE app.extras ADD COLUMN id uuid; END; $block$;
        """
        self.assertEqual(set(migration_mentions(sql)), {"app.people", "child.items", "app.extras", "app.more"})

    def test_snapshot_cross_check_fails_for_count_or_membership_drift(self):
        catalog = {"schemas": self.schemas, "tables": self.tables}
        snapshot = {"snapshot": {"entry_count": len(self.tables)},
                    "tables": [{"schema": t["schema"], "table": t["name"]} for t in self.tables.values()]}
        cross_check(catalog, snapshot)
        for bad in ({"snapshot": {"entry_count": 0}, "tables": snapshot["tables"]},
                    deepcopy(snapshot)):
            if bad["snapshot"]["entry_count"]:
                bad["tables"][0]["table"] = "decoy"
            with self.assertRaisesRegex(ValueError, "pgSchema counts differ"):
                cross_check(catalog, bad)

    def test_migration_only_fk_and_reverse_link(self):
        path = "0001_foreign_keys.sql"
        sql = """-- comment
ALTER TABLE "child"."items"
  ADD CONSTRAINT sql_only FOREIGN KEY (flag)
    REFERENCES app.people(person_id) ON UPDATE CASCADE ON DELETE SET NULL;
"""
        apply_migrations(self.tables, {path: sql})
        rebuild_reverse_references(self.tables)
        expected = {"path": path, "line": 2, "end_line": 4, "name": "sql_only",
                    "raw": "\n".join(sql.splitlines()[1:]), "columns": ["flag"],
                    "target_table": "app.people", "target_columns": ["person_id"], "on_delete": "set null"}
        self.assertEqual(self.tables["child.items"]["foreign_keys"][-1], expected)
        self.assertEqual(self.tables["app.people"]["referenced_by"][-1], dict(expected, source_table="child.items"))
        self.assertEqual(cross_schema_counts({"tables": self.tables})["child", "app"], 3)

    def test_migrations_rebuild_expression_index_and_drop_constraints_in_filename_order(self):
        expression = """CREATE UNIQUE INDEX ux ON child.items USING btree
  (parent_id, coalesce(prev_id::text, 'a,b')) WHERE prev_id IS NOT NULL;"""
        apply_migrations(self.tables, {
            "0003_rebuild.sql": """DROP INDEX child.ux;
""" + expression + """
ALTER TABLE child.items DROP CONSTRAINT drop_me, DROP CONSTRAINT unique_key;
ALTER TABLE child.items ADD CONSTRAINT kept_check CHECK (flag = true);
DROP INDEX IF EXISTS child.idx;
""",
            "0001_initial.sql": """ALTER TABLE child.items ADD CONSTRAINT drop_me UNIQUE (parent_id, key);
ALTER TABLE child.items ADD CONSTRAINT dropped_fk FOREIGN KEY (flag) REFERENCES app.people (person_id);
""",
            "0002_admin.sql": "ALTER TABLE child.items DROP CONSTRAINT dropped_fk;",
        })
        rebuild_reverse_references(self.tables)
        items = self.tables["child.items"]
        rows = {row.get("name", row["kind"]): row for row in items["constraints"]}
        self.assertFalse({"unique_key", "drop_me", "idx"} & rows.keys())
        self.assertFalse(any(row.get("name") == "dropped_fk" for row in self.tables["app.people"]["referenced_by"]))
        self.assertEqual(rows["kept_check"]["expression"], "flag = true")
        index = rows["ux"]
        self.assertEqual((index["kind"], index["path"], index["line"], index["end_line"]),
                         ("unique_index", "0003_rebuild.sql", 2, 3))
        self.assertEqual(index["keys"], ["parent_id", "coalesce(prev_id::text, 'a,b')"])
        self.assertIsNone(index["columns"])
        self.assertEqual(index["predicate"], "prev_id IS NOT NULL")
        self.assertEqual(index["raw"], expression)

    def test_commented_add_constraint(self):
        apply_migrations(self.tables, {"0001.sql":
            "ALTER TABLE child.items ADD /* separator */ CONSTRAINT inline CHECK (true);"})
        self.assertTrue(any(row.get("name") == "inline" for row in self.tables["child.items"]["constraints"]))

    def test_commented_drop_after_add(self):
        apply_migrations(self.tables, {"0001.sql": """
ALTER TABLE child.items ADD CONSTRAINT deleted CHECK (true);
ALTER TABLE child.items DROP /* separator */ CONSTRAINT deleted;
"""})
        self.assertFalse(any(row.get("name") == "deleted" for row in self.tables["child.items"]["constraints"]))

    def test_comment_before_check_preserves_expression(self):
        apply_migrations(self.tables, {"0001.sql":
            "ALTER TABLE child.items ADD CONSTRAINT compared /* leading comment ; */ CHECK (prev_id <> ';');"})
        row, = [row for row in self.tables["child.items"]["constraints"] if row.get("name") == "compared"]
        self.assertEqual(row["expression"], "prev_id <> ';'")

    def test_procedural_drop_index_uses_known_owner(self):
        apply_migrations(self.tables, {"0001.sql": "DO $$ BEGIN DROP INDEX child.idx; END; $$;"})
        table = self.tables["child.items"]
        self.assertTrue(any(row.get("name") == "idx" for row in table["constraints"]))
        self.assertIn("DROP INDEX child.idx;", [row["raw"] for row in table["unparsed"]])

    def test_single_quoted_do_and_literal_execute_with_exact_locators(self):
        apply_migrations(self.tables, {"0001.sql": """DO 'BEGIN
  ALTER TABLE child.items ADD CONSTRAINT direct CHECK (prev_id <> ''x'');
  EXECUTE ''DROP INDEX child.idx'';
  EXECUTE ''ALTER TABLE '' || target || '' ADD COLUMN extra int'';
END;';"""})
        table = self.tables["child.items"]
        self.assertFalse(any(row.get("name") == "direct" for row in table["constraints"]))
        rows = [row for row in table["unparsed"] if row["kind"] == "migration_ddl"]
        self.assertEqual([(row["line"], row["end_line"], row["raw"]) for row in rows], [
            (2, 2, "ALTER TABLE child.items ADD CONSTRAINT direct CHECK (prev_id <> ''x'');"),
            (3, 3, "EXECUTE ''DROP INDEX child.idx'';"),
        ])

    def test_procedural_scan_skips_quoted_identifiers(self):
        before = deepcopy(self.tables["child.items"])
        apply_migrations(self.tables, {"0001.sql": """
DO $$ DECLARE "ALTER TABLE child.items ADD CONSTRAINT bogus CHECK (true)" text;
BEGIN NULL; END; $$;
"""})
        self.assertEqual(self.tables["child.items"], before)

    def test_reflected_create_with_inline_references_and_named_checks(self):
        table = self.tables["child.items"]
        before = deepcopy(table["unparsed"])
        apply_migrations(self.tables, {"0001.sql": """
CREATE TABLE child.items (
  key uuid NOT NULL,
  parent_id uuid NOT NULL REFERENCES app.people(person_id) ON DELETE CASCADE,
  prev_id uuid REFERENCES child.items(key),
  flag boolean DEFAULT false,
  CONSTRAINT "check" CHECK ("prev_id" <> 'x, y }')
);
"""})
        rows = table["unparsed"][len(before):]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(row["status"] == "documented" for row in rows))

    def test_reflected_inline_reference_in_add_column(self):
        table = self.tables["child.items"]
        apply_migrations(self.tables, {"0001.sql":
            "ALTER TABLE child.items ADD COLUMN prev_id uuid REFERENCES child.items(key);"})
        self.assertEqual(table["unparsed"][-1]["status"], "documented")

    def test_superseded_nullability_and_check_leave_only_active_trigger(self):
        apply_migrations(self.tables, {"0001.sql": """
CREATE TABLE app.people (person_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  CONSTRAINT stale CHECK (true));
ALTER TABLE child.items ADD COLUMN parent_id uuid REFERENCES app.people(person_id) ON DELETE CASCADE;
""", "0002.sql": """
ALTER TABLE child.items ALTER COLUMN parent_id SET NOT NULL;
ALTER TABLE app.people DROP CONSTRAINT stale;
CREATE CONSTRAINT TRIGGER guard AFTER UPDATE ON app.people FOR EACH ROW EXECUTE FUNCTION app.guard();
"""})
        historical, documented = self.tables["child.items"]["unparsed"][-2:]
        self.assertEqual(documented["status"], "documented")
        self.assertEqual((historical["status"], historical["raw"]), ("historical", "ADD COLUMN parent_id uuid"))
        rows = self.tables["app.people"]["unparsed"]
        self.assertEqual([row["status"] for row in rows], ["historical", "active"])
        self.assertIn("제약 트리거", rows[-1]["reason"])

    def test_mixed_alter_retains_only_unhandled_clause_at_exact_lines(self):
        apply_migrations(self.tables, {"0001.sql": """ALTER TABLE child.items
  ADD COLUMN prev_id uuid REFERENCES child.items(key),
  ADD CONSTRAINT added CHECK (flag),
  SET (
    fillfactor = 70
  );
"""})
        rows = [row for row in self.tables["child.items"]["unparsed"] if row["kind"] == "migration_ddl"]
        self.assertEqual([(row["status"], row["line"], row["end_line"], row["raw"]) for row in rows], [
            ("documented", 2, 2, "ADD COLUMN prev_id uuid REFERENCES child.items(key)"),
            ("active", 4, 6, "SET (\n    fillfactor = 70\n  )"),
        ])

    def test_unrecognized_ddl_has_the_table_and_a_verbatim_excerpt(self):
        ddl = "ALTER TABLE child.items SET (fillfactor = 70);"
        trigger = "CREATE TRIGGER guard BEFORE UPDATE ON child.items FOR EACH ROW EXECUTE FUNCTION app.guard();"
        inline = "ALTER TABLE child.items ADD CONSTRAINT inside_do CHECK (flag = true);"
        path = "0010_storage.sql"
        apply_migrations(self.tables, {path: f"-- comment\n{ddl}\n{trigger}\nDO $$ BEGIN {inline} END; $$;"})
        rows = [row for row in self.tables["child.items"]["unparsed"] if row["kind"] == "migration_ddl"]
        self.assertEqual([(row["path"], row["line"], row["end_line"], row["raw"], row["status"]) for row in rows],
                         [(path, n, n, raw, "active") for n, raw in enumerate([ddl, trigger, inline], 2)])
        self.assertTrue(all(row["reason"] for row in rows))
        self.assertFalse(any(row.get("name") == "inside_do" for row in self.tables["child.items"]["constraints"]))

    def test_survey_discrepancy_cites_title_and_response_evidence(self):
        root = Path(__file__).resolve().parents[1]
        bundle = json.loads((root / "atlas/bundles/database.json").read_text())
        handler = "apps/platform-api/src/modules/findings/evidence.ts"
        ranges = {(row["start_line"], row["end_line"]) for row in bundle["sources"] if row.get("path") == handler}
        self.assertTrue({(53, 59), (397, 406)} <= ranges)
        finding = (root / "apps/docs/content/docs/server-data/database/finding.mdx").read_text()
        discrepancy = next(line for line in finding.splitlines() if "공개 가능한 제목" in line)
        for start, end in ((53, 59), (397, 406)):
            self.assertIn(f'path="{handler}" lines="L{start}-L{end}"', discrepancy)

    def test_route_trace_resolves_nested_spreads_imported_callers_and_whitespace_sql(self):
        routes_file = MODULE_ROOT + "voc/routes.ts"
        files = {
            routes_file: """\
import type { FindingsService } from '../findings/index.js';
type Options = { findingsService: FindingsService };
export const plugin = (app, opts: Options) => app.get('/inventory', () => opts.findingsService.read());
""",
            **mounted("modules/voc/routes", "plugin", "{ findingsService: createFindingsService(db) }",
                      "import { createFindingsService } from './modules/findings/service.js';"),
            FINDINGS_MODULE + "index.ts": "export { type FindingsService } from './service.js';",
            FINDINGS_MODULE + "service.ts": """\
import { makeEvidence } from './evidence.js';
export function createFindingsService(deps) {
  return { ...makeEvidence(deps) };
}
export type FindingsService = ReturnType<typeof createFindingsService>;
""",
            FINDINGS_MODULE + "evidence.ts": """\
import { makeInventory } from './inventory.js';
export function makeEvidence(deps) {
  return { ...makeInventory(deps) };
}
""",
            FINDINGS_MODULE + "inventory.ts": """\
import { getItems as readRows } from './repo.js';
export function makeInventory(deps) {
  async function read() {
    return readRows(deps);
  }
  return { read };
}
""",
            FINDINGS_MODULE + "repo.ts": """\
import { people as persons } from '../../db/schema/parent.js'; import { sql } from 'drizzle-orm';
export async function getItems(db) {
  const decoy = "sql`SELECT * FROM finding.extras`";
  return db.execute(sql
    `SELECT * FROM finding.items JOIN ${persons} ON true`);
}
""",
        }
        _, tables = parse_tables({
            SCHEMA + "parent.ts": PARENT.replace("pgSchema('app')", "pgSchema('finding')"),
            SCHEMA + "child.ts": CHILD.replace("pgSchema('child')", "pgSchema('finding')"),
        })
        routes = [{"file": routes_file, "start_line": 3, "end_line": 3,
                   "method": "GET", "path": "/inventory"}]
        trace_routes({"tables": tables}, routes, files)
        for key in ("finding.items", "finding.people"):
            row, = tables[key]["apis"]
            self.assertEqual(row["route"], "/inventory")
            self.assertEqual(row["handler"]["path"], routes_file)
            self.assertEqual([Path(step["path"]).name for step in row["chain"]],
                             ["service.ts", "evidence.ts", "inventory.ts", "inventory.ts", "repo.ts"])
            self.assertEqual(row["operation"], dict(path=FINDINGS_MODULE + "repo.ts", line=4, end_line=5))
        self.assertEqual(tables["finding.extras"]["apis"], [])

    def test_route_trace_lists_a_composed_factory_once_in_the_call_path(self):
        routes_file = MODULE_ROOT + "voc/routes.ts"
        files = {
            routes_file: """\
import type { ClusterService } from '../voc-clusters/service.js';
type Options = { clusterService: ClusterService };
export const plugin = (app, opts: Options) => app.get('/clusters', () => opts.clusterService.list());
""",
            **mounted("modules/voc/routes", "plugin", "{ clusterService: createVocClusterService(db) }",
                      "import { createVocClusterService } from './modules/voc-clusters/service.js';"),
            MODULE_ROOT + "voc-clusters/service.ts": """\
import { createReader } from './reader.js';
export function createVocClusterService(deps) {
  const reader = createReader(deps);
  return { list: reader.list };
}
export type ClusterService = ReturnType<typeof createVocClusterService>;
""",
            MODULE_ROOT + "voc-clusters/reader.ts": """\
import { items } from '../../db/schema/child.js';
export function createReader(deps) {
  async function list() {
    return deps.select().from(items);
  }
  return { list };
}
""",
        }
        _, tables = parse_tables({SCHEMA + "child.ts": CHILD})
        routes = [{"file": routes_file, "start_line": 3, "end_line": 3, "method": "GET", "path": "/clusters"}]
        trace_routes({"tables": tables}, routes, files)
        row, = tables["child.items"]["apis"]
        self.assertEqual([Path(step["path"]).name for step in row["chain"]], ["service.ts", "reader.ts", "reader.ts"])

    def test_route_trace_follows_destructured_pick_deps_and_reads_views_through_their_base_table(self):
        routes_file = MODULE_ROOT + "notifications/routes.ts"
        files = {
            routes_file: """\
import type { FastifyPluginAsync } from 'fastify';
import type { NotificationService } from './service.js';

export const notificationRoutes: FastifyPluginAsync<{
  notificationService: Pick<NotificationService, 'sendNote'>;
}> = async (app, opts) => {
  const { notificationService } = opts;
  app.post('/notes', async () => notificationService.sendNote());
};
""",
            **mounted("modules/notifications/routes", "notificationRoutes",
                      "{ notificationService: createNotificationService({ auditService: createAuditService() }) }",
                      "import { createNotificationService } from './modules/notifications/service.js'; "
                      "import { createAuditService } from './modules/core/audit.js';"),
            MODULE_ROOT + "notifications/service.ts": """\
import type { AuditService } from '../core/audit.js';
export interface NotificationDeps { auditService: AuditService; }
export function createNotificationService(deps: NotificationDeps) {
  async function sendNote(): Promise<{ ok: boolean; count: number }> {
    await deps.auditService.record();
    return { ok: true, count: 1 };
  }
  return { sendNote };
}
export type NotificationService = ReturnType<typeof createNotificationService>;
""",
            MODULE_ROOT + "core/audit.ts": DB + """\
export function createAuditService() {
  async function record<T>(): Promise<{ ok: boolean }> {
    return saveAudit();
  }
  return { record };
}
export type AuditService = ReturnType<typeof createAuditService>;
async function saveAudit() {
  return db.execute(sql`SELECT 1 FROM core.entity_links_app`);
}
""",
        }
        schema = """\
import { pgSchema, uuid } from 'drizzle-orm/pg-core';
export const coreSchema = pgSchema('core');
export const entityLinks = coreSchema.table('entity_links', { id: uuid('id').primaryKey() });
"""
        routes = [{"file": routes_file, "start_line": 8, "end_line": 8, "method": "POST", "path": "/notes"}]
        for views, expected in (({"core.entity_links_app": {"table": "core.entity_links"}}, ["/notes"]), ({}, [])):
            _, tables = parse_tables({SCHEMA + "core.ts": schema})
            trace_routes({"tables": tables, "views": views}, routes, files)
            self.assertEqual([r["route"] for r in tables["core.entity_links"]["apis"]], expected)

    def test_table_alias_yields_to_shadowing_declarations_and_parameters(self):
        routes_file = MODULE_ROOT + "eqv/repo.ts"
        files = {**mounted("modules/eqv/repo", "register"), routes_file: DB + """\
import { aliasRules, typeDictionaries } from '../../db/schema/eqv.js';
const t = aliasRules;
export async function first() {
  const t = typeDictionaries;
  return db.select().from(t);
}
export async function second(kind: 'rules' | 'other') {
  if (kind === 'rules') {
    const t = aliasRules;
    return db.select().from(t);
  }
  const t = pick(kind);
  return db.select().from(t);
}
export async function third(t) {
  return db.select().from(t);
}
export async function fourth() {
  return db.select().from(t);
}
export function register(app) {
  app.get('/first', first);
  app.get('/second', () => second('rules'));
  app.get('/third', third);
  app.get('/fourth', fourth);
}
"""}
        eqv_src = """\
import { pgSchema, uuid } from 'drizzle-orm/pg-core';
export const eqvSchema = pgSchema('eqv');
export const aliasRules = eqvSchema.table('alias_rules', { id: uuid('id').primaryKey() });
export const typeDictionaries = eqvSchema.table('type_dictionary', { id: uuid('id').primaryKey() });
"""
        _, tables = parse_tables({SCHEMA + "eqv.ts": eqv_src})
        routes = [{"file": routes_file, "start_line": first, "end_line": last, "method": "GET", "path": f"/{name}"}
                  for name, first, last in (("first", 22, 22), ("second", 23, 23), ("third", 24, 24), ("fourth", 25, 25))]
        trace_routes({"tables": tables}, routes, files)
        self.assertEqual([r["route"] for r in tables["eqv.alias_rules"]["apis"]], ["/second", "/fourth"])
        self.assertEqual([r["route"] for r in tables["eqv.type_dictionary"]["apis"]], ["/first"])

    def test_view_reads_map_to_their_only_base_table(self):
        views = view_base_tables({
            "0001.sql": """\
-- app.people inside a comment
CREATE VIEW "app"."people_app" WITH (security_barrier = true) AS (
  select "id" from "app"."people" where "app"."people"."ref" is null
);
CREATE VIEW app.mixed AS select 1 from app.people join child.items on true;
CREATE VIEW app.extra AS select 1 from app.extras;
DROP VIEW app.extra;
""",
            "0002.sql": "CREATE VIEW app.renamed AS select 1 from app.extras;\nALTER VIEW app.renamed RENAME TO moved;\n",
        }, self.tables)
        self.assertEqual(views, {"app.people_app": {"table": "app.people", "path": "0001.sql", "line": 2}})

    def test_table_links_reach_schema_pages_and_same_page_anchors(self):
        catalog = {"schemas": ["core", "finding", "survey"],
                   "tables": {"core.actors": {}, "finding.findings": {}, "survey.surveys": {}}}
        self.assertEqual(slug_link("core.actors", catalog, "finding"), "[` core.actors `](/docs/server-data/database/core/#actors)")
        self.assertEqual(slug_link("finding.findings", catalog, "finding"), "[` finding.findings `](#findings)")
        self.assertEqual(slug_link("core.actors", catalog, "core"), "[` core.actors `](#actors)")
        self.assertEqual(slug_link("survey.surveys", catalog, "finding"), "[` survey.surveys `](/docs/server-data/database/survey/#surveys)")

    def test_erd_groups_pack_connected_hubs_and_draw_every_foreign_key_once(self):
        head = """\
import { pgSchema, uuid } from 'drizzle-orm/pg-core';
export const app = pgSchema('app');
export const people = app.table('people', { id: uuid('id').primaryKey(), parent: uuid('parent').references(() => people.id) });
export const a_teams = app.table('a_teams', { id: uuid('id').primaryKey(), lead: uuid('lead').references(() => people.id) });
"""
        team_fk = ", team: uuid('team').references(() => a_teams.id)"
        children = "\n".join(
            f"export const t{n} = app.table('t{n}', {{ id: uuid('id').primaryKey(), owner: uuid('owner').references(() => people.id)"
            f"{team_fk if n < 3 else ''} }});"
            for n in range(1, 9))
        _, tables = parse_tables({SCHEMA + "app.ts": head + children})
        schema_tables = list(tables.values())
        groups, loose = erd_groups("app", schema_tables)
        self.assertEqual(loose, [])
        keys = {(fk["target_table"].split(".")[1], table["name"]) for table in schema_tables for fk in table["foreign_keys"]}
        self.assertEqual(Counter((hub, name) for _, chunks in groups for hub, owners in chunks for name in owners),
                         Counter(keys))
        self.assertEqual({name for names, _ in groups for name in names}, {table["name"] for table in schema_tables})
        roles = {table["name"]: {"label": table["name"]} for table in schema_tables}
        members = {table["name"]: table for table in schema_tables}
        self.assertEqual(len(groups), 2)
        self.assertTrue(all(len(names) <= 7 for names, _ in groups))
        names, chunks = next(group for group in groups if "a_teams" in dict(group[1]))
        self.assertIn("people", dict(chunks))
        self.assertIn('a_teams |o..o{ t1 : "team"', erd_lines("app", names, members, roles, chunks))

        diagrams = [chart for _, chart in erd_sections("app", schema_tables, roles, groups)]
        self.assertEqual(sum('people |o..o{ people : "parent"' in chart for chart in diagrams), 1)
        self.assertEqual(sum("%% atlas: er-self-reference" in chart for chart in diagrams), 1)
        for chart in diagrams:
            self.assertEqual("%% atlas: er-self-reference" in chart, 'people |o..o{ people : "parent"' in chart)

        pair = ("export const app = pgSchema('app');\n"
                "export const a = app.table('a', { id: uuid('id').primaryKey() });\n"
                "export const b = app.table('b', { id: uuid('id').primaryKey(), a: uuid('a').notNull().references(() => a.id) });\n")
        _, tables = parse_tables({SCHEMA + "pair.ts": pair})
        self.assertEqual(erd_groups("app", list(tables.values())), ([({"a", "b"}, [("a", ["b"])])], []))
        self.assertEqual(edge_label(["finding_id", "actor_id"]), "finding_id, actor_id")
        self.assertEqual(edge_label(["default_survey_operator_actor_id"]), "default_survey_<br>operator_actor_id")
        self.assertEqual(edge_label(["survey_id", "branch_parent_question_id"]), "survey_id,<br>branch_parent_<br>question_id")
        lone = ("export const app = pgSchema('app');\n"
                "export const a = app.table('a', { id: uuid('id').primaryKey() });\n"
                "export const b = app.table('b', { id: uuid('id').primaryKey() });\n")
        _, tables = parse_tables({SCHEMA + "lone.ts": lone})
        self.assertEqual(erd_groups("app", list(tables.values())), ([], ["a", "b"]))
        roles = {table["name"]: {"label": table["name"]} for table in tables.values()}
        self.assertEqual(list(erd_sections("app", list(tables.values()), roles, [])), [])
        unlinked = lone + "export const c = app.table('c', { id: uuid('id').primaryKey(), a: uuid('a').references(() => a.id) });\n"
        _, tables = parse_tables({SCHEMA + "unlinked.ts": unlinked})
        self.assertEqual(erd_groups("app", list(tables.values())), ([({"a", "c"}, [("a", ["c"])])], ["b"]))
        chain = pair + "export const c = app.table('c', { id: uuid('id').primaryKey(), b: uuid('b').references(() => b.id) });\n"
        _, tables = parse_tables({SCHEMA + "chain.ts": chain})
        self.assertEqual(erd_groups("app", list(tables.values())), ([({"a", "b", "c"}, [("a", ["b"]), ("b", ["c"])])], []))
        self_ref = chain + "export const d = app.table('d', { id: uuid('id').primaryKey(), parent: uuid('parent').references(() => d.id) });\n"
        _, tables = parse_tables({SCHEMA + "self_ref.ts": self_ref})
        self.assertEqual(erd_groups("app", list(tables.values())), (
            [({"a", "b", "c", "d"}, [("a", ["b"]), ("b", ["c"]), ("d", ["d"])])], [],
        ))

    def test_route_trace_handles_union_literal_returns_inner_arrows_object_return_types_and_callbacks(self):
        routes_file = MODULE_ROOT + "admin/routes.ts"
        files = {
            routes_file: """\
import type { AdminService } from './service.js';
export const adminRoutes = async (app, opts: { adminService: AdminService }) => {
  const { adminService } = opts;
  app.post('/items', async () => adminService.save());
  for (const r of [{ read: adminService.list }]) {
    app.get('/items', async () => r.read());
  }
};
""",
            **mounted("modules/admin/routes", "adminRoutes", "{ adminService: createAdminService() }",
                      "import { createAdminService } from './modules/admin/service.js';"),
            MODULE_ROOT + "admin/service.ts": DB + """\
import { items } from '../../db/schema/child.js';
export function statusOf(): 'ok' | 'missing' {
  return 'ok';
}
export function createAdminService() {
  async function save() {
    const run = async () => {
      return db.insert(items).values({});
    };
    return run();
  }
  return {
    save,
    async list(): Promise<{ rows: unknown[] }> {
      return { rows: await db.select().from(items) };
    },
  };
}
export type AdminService = ReturnType<typeof createAdminService>;
""",
        }
        _, tables = parse_tables({SCHEMA + "child.ts": CHILD})
        routes = [
            {"file": routes_file, "start_line": 4, "end_line": 4, "method": "POST", "path": "/items"},
            {"file": routes_file, "start_line": 5, "end_line": 7, "method": "GET", "path": "/items"},
        ]
        trace_routes({"tables": tables}, routes, files)
        self.assertEqual([(r["method"], r["route"]) for r in tables["child.items"]["apis"]],
                         [("POST", "/items"), ("GET", "/items")])

    def trace_fixture(self, source, registrations, *, mounts=None, contract=None, registration_end=None):
        file = MODULE_ROOT + "example/routes.ts"
        _, tables = parse_tables({SCHEMA + "parent.ts": PARENT, SCHEMA + "child.ts": CHILD})
        catalog = {"tables": tables}
        routes = []
        for marker, method, path in registrations:
            line, text = next((number, text) for number, text in enumerate(source.splitlines(), 1)
                              if marker in text)
            self.assertIn("app.", text)
            end = line if registration_end is None else next(
                number for number, text in enumerate(source.splitlines(), 1)
                if number >= line and text.strip() == registration_end
            )
            routes.append(dict(file=file, start_line=line, end_line=end, method=method, path=path))
        files = {**(mounted("modules/example/routes", "register") if mounts is None else mounts), file: DB + source}
        if contract is not None:
            files["packages/sdk/contract-schemas/src/index.ts"] = 'import { z } from "zod/v4";\n' + contract
        trace_routes(catalog, routes, files)
        return catalog

    def test_parsed_command_switch_refines_a_local_alias_per_case(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
import { commandSchema } from '@ap/contract-schemas';
export function register(app) {
  app.post('/commands', async (req, reply) => {
    const parsed = commandSchema.safeParse(req.body);
    if (!parsed.success) return reply.code(400).send({});
    const command = parsed.data;
    switch (command.op) {
      case 'issue': return reply.code(200).send(await issue(command));
      case 'revoke': return reply.code(200).send(await revoke(command));
      default: return db.delete(people);
    }
  });
}
async function issue(cmd) {
  if (cmd.op === 'issue') return db.insert(items).values({});
  return db.delete(people);
}
async function revoke(cmd) {
  if (cmd.op === 'revoke') return db.delete(items);
  return db.delete(people);
}
""", [("app.post", "POST", "/commands")], registration_end="});", contract="""
export const commandSchema = z.discriminatedUnion('op', [
  z.strictObject({ op: z.literal('issue') }),
  z.strictObject({ op: z.literal('revoke') }),
]);
""")
        self.assertEqual({r["operation"]["line"] for r in catalog["tables"]["child.items"]["apis"]}, {17, 21})
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])

    def trace_refinement_fixture(self, schema):
        return self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
import { commandSchema } from '@ap/contract-schemas';
const MALFORMED = Symbol();
export function register(app) {
  app.post('/commands', async (req) => {
    const parsed = req.body === MALFORMED ? null : commandSchema.safeParse(req.body);
    if (!parsed?.success) return;
    const command = parsed.data;
    switch (command.op) {
      case 'list': return db.select().from(items);
      case 'remove': return db.delete(people);
    }
  });
}
""", [("app.post", "POST", "/commands")], registration_end="});", contract="""
const list = z.strictObject({ op: z.literal('list') });
const remove = z.strictObject({ op: z.literal('remove') });
export const commandSchema = """ + schema + ";\n")

    def test_rejecting_pipeline_refinement_leaves_no_confirmed_cases(self):
        catalog = self.trace_refinement_fixture(
            "z.unknown().refine(() => false, { abort: true }).pipe(z.union([list, remove]))"
        )
        self.assertEqual(catalog["tables"]["child.items"]["apis"], [])
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])
        self.assertEqual(catalog["route_trace"]["skipped"], {"unresolved_call_or_branch": 1})

    def test_mixed_union_keeps_accepted_case_and_marks_refined_case_unknown(self):
        catalog = self.trace_refinement_fixture(
            "z.unknown().pipe(z.union([list, remove.refine(() => false)]))"
        )
        self.assertEqual({r["operation"]["line"] for r in catalog["tables"]["child.items"]["apis"]}, {11})
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])
        self.assertEqual(catalog["route_trace"]["partial"].get("unresolved_branch"), 1)

    def test_optional_parse_result_dispatches_through_service_parameter(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
import { commandSchema } from '@ap/contract-schemas';
const MALFORMED = Symbol();
function createService() {
  async function execute(session, cmd) {
    switch (cmd.op) {
      case 'list': return cmd.op === 'list' && db.select().from(items);
      case 'remove': return cmd.op === 'remove' && db.delete(people);
      case 'unreachable': return db.delete(items);
    }
  }
  return { execute };
}
export function register(app) {
  const service = createService();
  app.post('/commands', async (req, reply) => {
    const parsed = req.body === MALFORMED ? null : commandSchema.safeParse(req.body);
    if (!parsed?.success) return reply.code(400).send({});
    return reply.send(await service.execute({}, parsed.data));
  });
}
""", [("app.post", "POST", "/commands")], registration_end="});", contract="""
const command = (op, shape) => z.strictObject({ op: z.literal(op), ...shape });
const union = z.discriminatedUnion('op', [command('list', {}), command('remove', {}), unknownVariant()]);
export const commandSchema = z.unknown().pipe(union);
""")
        self.assertEqual({r["operation"]["line"] for r in catalog["tables"]["child.items"]["apis"]}, {8})
        self.assertEqual({r["operation"]["line"] for r in catalog["tables"]["app.people"]["apis"]}, {9})
        self.assertEqual(catalog["route_trace"]["partial"].get("unresolved_branch"), 1)

    def test_notice_save_delete_only_reach_their_own_write_operations(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
function parse(operation, body) {
  if (body.invalid) return { ok: false };
  if (operation === 'delete') return { ok: true, input: { kind: 'delete' } };
  if (body.id) return { ok: true, input: { kind: 'update' } };
  return { ok: true, input: { kind: 'create' } };
}
function write(operation, body) {
  const result = parse(operation, body);
  if (!result.ok) return;
  const { input } = result;
  return db.transaction(() => {
    if (input.kind === 'delete') return db.delete(items); // delete
    if (input.kind === 'update') return db.update(items).set({}); // update
    return db.insert(items).values({}); // insert
  });
}
export function register(app) {
  for (const [path, operation] of [['/notices/save', 'save'], ['/notices/delete', 'delete']] as const) {
    app.post(path, (req) => write(operation, req.body));
  }
}
""", [("app.post(path", "POST", f"/notices/{kind}") for kind in ("save", "delete")])
        by_route = {}
        for row in catalog["tables"]["child.items"]["apis"]:
            by_route.setdefault(row["route"], set()).add(row["operation"]["line"])
        self.assertEqual(by_route, {"/notices/save": {14, 15}, "/notices/delete": {13}})

    def test_archive_never_reaches_share_mutations_and_share_never_reaches_archive(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
function write(action) {
  return db.transaction(async (tx) => {
    if (action === 'share') {
      await tx.delete(items);
      await tx.insert(items).values({});
    }
    if (action === 'archive') await tx.update(people).set({});
  });
}
export function register(app) {
  for (const route of [
    { method: 'POST', url: '/archive', action: 'archive' },
    { method: 'PUT', url: '/shares', action: 'share' },
  ]) {
    app.route({ method: route.method, url: route.url, handler: () => write(route.action) });
  }
}
""", [("app.route", "POST", "/archive"), ("app.route", "PUT", "/shares")])
        self.assertEqual([r["route"] for r in catalog["tables"]["child.items"]["apis"]], ["/shares", "/shares"])
        self.assertEqual([r["route"] for r in catalog["tables"]["app.people"]["apis"]], ["/archive"])

    def test_descriptor_selection_resolves_callbacks_by_method_and_path_without_cross_attribution(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
const service = { items: () => db.select().from(items), people: () => db.select().from(people) };
export function register(app) {
  const routes = [
    { method: 'GET', url: '/items', read: service.items },
    { method: 'POST', url: '/items', read: service.people },
  ];
  for (const route of routes) {
    app.route({ method: route.method, url: route.url, handler: () => route.read() });
  }
}
""", [("app.route", method, "/items") for method in ("GET", "POST", "PUT")]
     + [("app.route", "GET", "/missing")])
        self.assertEqual([r["method"] for r in catalog["tables"]["child.items"]["apis"]], ["GET"])
        self.assertEqual([r["method"] for r in catalog["tables"]["app.people"]["apis"]], ["POST"])
        self.assertEqual(catalog["route_trace"]["skipped"], {"unresolved_registration": 2})

    def test_shadowed_receivers_and_bare_callback_references_do_not_count_as_calls(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
export function createService() { return { read: () => db.select().from(items) }; }
type Options = { service: ReturnType<typeof createService> };
export function register(app, opts: Options) {
  const { service } = opts;
  app.get('/direct', () => service.read());
  app.get('/shadowed', () => { const service = { read: () => 42 }; return service.read(); });
  app.get('/reference', () => ({ read: opts.service.read }));
  app.get('/unknown', () => notResolved(opts.service.read));
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("direct", "shadowed", "reference", "unknown")],
            mounts=mounted("modules/example/routes", "register", "{ service: createService() }",
                           "import { createService } from './modules/example/routes.js';"))
        self.assertEqual([r["route"] for r in catalog["tables"]["child.items"]["apis"]], ["/direct"])
        self.assertEqual(catalog["route_trace"]["skipped"],
                         {"no_table_operation": 2, "unresolved_call_or_branch": 1})

    def test_nested_mount_excludes_relative_menu_port_and_requires_exact_path(self):
        routes = [("app.post('/',", "POST", "/"), ("app.get('/items'", "GET", "/api/v1/menu-query/items"),
                  ("app.get('/items'", "GET", "/items")]
        mounts = mounted("modules/example/wrapper", "wrapper", "{ prefix }",
                         "const prefix = '/api/v1/menu-query';")
        mounts[MODULE_ROOT + "example/wrapper.ts"] = """\
import { register } from './routes.js';
export async function wrapper(app) { await app.register(register); }
"""
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
export function register(app) {
  app.post('/', () => db.delete(items));
  app.get('/items', () => db.select().from(items));
}
""", routes, mounts=mounts)
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]],
                         ["/api/v1/menu-query/items"])
        self.assertEqual(catalog["route_trace"]["skipped"], {"menu_dispatch": 1, "unresolved_registration": 1})

    def test_dynamic_mount_prefix_withholds_relative_registration(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
export const register = (app) => app.get('/items', () => db.select().from(items));
""", [("app.get", "GET", "/items")],
            mounts=mounted("modules/example/routes", "register", "{ prefix: getPrefix() }"))
        self.assertEqual(catalog["route_trace"]["skipped"], {"unresolved_registration": 1})

    def test_short_circuits_skip_query_execution(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
export function register(app) {
  app.get('/nullish', async () => 'present' ?? await db.delete(items));
  app.get('/or', async () => true || await db.delete(items));
  app.get('/and', async () => false && await db.delete(items));
  app.get('/fallback', async () => null ?? await db.delete(items));
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("nullish", "or", "and", "fallback")])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]], ["/fallback"])

    def test_assignments_and_unsupported_effects_invalidate_dependent_branches(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
export function register(app) {
  app.get('/field', () => { const state = { action: 'delete' }; state.action = 'read'; if (state.action === 'delete') return db.delete(items); });
  app.get('/array', () => { const state = ['delete']; state[0] = 'read'; if (state[0] === 'delete') return db.delete(items); });
  app.get('/binding', () => { let action = 'delete'; action = 'read'; if (action === 'delete') return db.delete(items); });
  app.get('/compound', () => { const state = { action: 'delete' }; state.action += 'x'; if (state.action === 'delete') return db.delete(items); });
  app.get('/opaque', () => { const state = { action: 'delete' }; unknown(state); if (state.action === 'delete') return db.delete(items); });
  app.get('/unknown-rhs', () => { let action = 'delete'; unknown() ?? (action = 'read'); if (action === 'delete') return db.delete(items); });
  app.get('/capture', () => { let action = 'delete'; const mutate = () => { action = 'read'; }; mutate(); if (action === 'delete') return db.delete(items); });
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("field", "array", "binding", "compound", "opaque", "unknown-rhs", "capture")])
        self.assertEqual(catalog["tables"]["child.items"]["apis"], [])
        self.assertEqual(catalog["route_trace"]["skipped"], {"no_table_operation": 3, "unresolved_call_or_branch": 4})

    def test_registered_options_select_the_configured_service_and_withhold_unknown_service(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
function createDefaultService() { return { read: () => db.select().from(items) }; }
export function createConfiguredService() { return { read: () => db.select().from(people) }; }
export function register(app, opts: { service: ReturnType<typeof createDefaultService> }) {
  app.get('/read', () => opts.service.read());
}
""", [("app.get", "GET", "/configured/read"), ("app.get", "GET", "/unknown/read")],
            mounts=mounted("modules/example/routes", "register",
                           "{ prefix: '/configured', service: configured }",
                           "import { createConfiguredService } from './modules/example/routes.js';",
                           before="const configured = createConfiguredService();",
                           after="app.register(register, { prefix: '/unknown', service: loadService() });"))
        self.assertEqual(catalog["tables"]["child.items"]["apis"], [])
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]], ["/configured/read"])
        self.assertEqual(catalog["route_trace"]["skipped"], {"unresolved_call_or_branch": 1})

    def test_only_consumed_proven_drizzle_builders_emit_operations(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
function getMap() { return new Map(); } function getQueue() { return new Queue(); }
function query() { return db.select().from(items).leftJoin(people, true); }
export function register(app) {
  app.get('/map', async () => await getMap().delete(items));
  app.get('/queue', async () => await getQueue().execute(sql`SELECT * FROM child.items`));
  app.get('/abandoned', () => { const unused = db.delete(items); query(); return 204; });
  app.get('/raw-abandoned', () => { db.execute(sql`SELECT * FROM child.items`); return 204; });
  app.get('/wrapped', () => ({ query: query() }));
  app.get('/awaited', async () => { const q = query(); return await q; });
  app.get('/returned', () => query());
  app.get('/executed', () => { db.delete(items).where(true).execute(); });
  app.get('/transaction', () => db.transaction(async (tx) => tx.insert(items).values({})));
  app.get('/raw', () => db.execute(sql`SELECT * FROM child.items`));
  app.get('/parallel', () => Promise.all([db.select().from(items)]));
  app.get('/prepared', () => query().prepare('items').execute());
  app.get('/prepared-only', async () => await query().prepare('items'));
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in
          ("map", "queue", "abandoned", "raw-abandoned", "wrapped", "awaited", "returned", "executed",
           "transaction", "raw", "parallel", "prepared", "prepared-only")])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]],
                         ["/awaited", "/returned", "/executed", "/transaction", "/raw", "/parallel", "/prepared"])
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]],
                         ["/awaited", "/returned", "/prepared"])

    def test_api_token_service_registration_folds_constant_template_urls(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
const API_TOKEN_ROUTE_PREFIX = '/api-tokens';
export function register(app) {
  app.route({ method: 'GET', url: `${API_TOKEN_ROUTE_PREFIX}/service`, handler: () => db.select().from(items) });
  app.route({ method: 'POST', url: `${API_TOKEN_ROUTE_PREFIX}/service`, handler: () => db.insert(items).values({}) });
  app.route({ method: 'POST', url: `${API_TOKEN_ROUTE_PREFIX}/service/:id/revoke`, handler: () => db.delete(items) });
  app.route({ method: 'GET', url: `${API_TOKEN_ROUTE_PREFIX}/${2}/${true}`, handler: () => db.select().from(items) });
}
""", [("method: 'GET', url:", "GET", "/api-tokens/service"),
        ("method: 'POST', url:", "POST", "/api-tokens/service"),
        ("/:id/revoke", "POST", "/api-tokens/service/:id/revoke"),
        ("${2}", "GET", "/api-tokens/2/true")])
        self.assertEqual([(row["method"], row["route"]) for row in catalog["tables"]["child.items"]["apis"]],
                         [("GET", "/api-tokens/service"), ("POST", "/api-tokens/service"),
                          ("POST", "/api-tokens/service/:id/revoke"), ("GET", "/api-tokens/2/true")])

    def test_batched_concrete_map_keeps_query_objects_for_the_following_count(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
function query(view, tab) {
  return { view, ...(tab !== undefined ? { tab } : {}) };
}
function count(args) {
  if (args.tab !== 'no-link') return 0;
  return db.select().from(items);
}
function build() {
  const entries = [['voc.inbox', 'inbox'], ['voc.inbox.no-link', 'inbox', 'no-link']];
  return entries.map(([, view, tab]) => query(view, tab));
}
export function register(app) {
  app.get('/counts', () => Promise.all(build().map((args) => count(args))));
}
""", [("app.get", "GET", "/counts")])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]], ["/counts"])

    def test_joined_predicate_fragments_map_a_view_to_its_base_table(self):
        file = MODULE_ROOT + "example/routes.ts"
        source = DB + """\
import { pgSchema } from 'drizzle-orm/pg-core';
import { items } from '../../db/schema/child.js';
const childSchema = pgSchema('child');
const itemsApp = childSchema.view('items_app').with({ securityBarrier: true }).as((qb) => qb.select().from(items));
function predicate(tab) {
  const wheres = [sql`flag IS TRUE`];
  if (tab === 'no-link') {
    wheres.push(sql`NOT EXISTS (SELECT 1 FROM ${itemsApp} a) AND NOT EXISTS (SELECT 1 FROM app.people p)`);
  }
  return wheres;
}
function count(tab) {
  return db.execute(sql`SELECT count(*) FROM ${items} WHERE ${sql.join(predicate(tab), sql` AND `)}`);
}
export function register(app) {
  app.get('/counts', () => count('no-link'));
}
"""
        line = next(number for number, text in enumerate(source.splitlines(), 1) if "app.get" in text)
        _, tables = parse_tables({SCHEMA + "parent.ts": PARENT, SCHEMA + "child.ts": CHILD})
        trace_routes({"tables": tables, "views": {"child.items_app": {"table": "child.items"}}},
                     [{"file": file, "start_line": line, "end_line": line, "method": "GET", "path": "/counts"}],
                     {**mounted("modules/example/routes", "register"), file: source})
        self.assertEqual([row["route"] for row in tables["child.items"]["apis"]], ["/counts"])
        self.assertEqual([row["route"] for row in tables["app.people"]["apis"]], ["/counts"])

    def test_unresolved_nullish_fallback_reaches_a_later_delegated_read(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
function createService() { return { check: () => db.select().from(items) }; }
async function readFallback() { return db.select().from(people); }
export function register(app, opts) {
  const registries = [...new Set((opts.items ?? []).flatMap((item) => item.registry ? [item.registry] : []))];
  const capabilities = registries[0] ?? { has: () => true };
  const service = createService();
  app.get('/check', () => { if (!capabilities.has('known')) return; return service.check(); });
  app.get('/fallback-only', async () => unknown() ?? readFallback());
}
""", [("app.get('/check'", "GET", "/check"), ("app.get('/fallback-only'", "GET", "/fallback-only")])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]], ["/check"])
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])

    def test_nullish_scope_fallback_still_runs_the_count_after_an_empty_scope_guard(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
function loadRows() { return { kind: 'all', managedSystemIds: [] }; }
function scopeOf(readRows) {
  return readRows?.() ?? loadRows();
}
function count(scope) {
  if (scope.kind === 'scoped' && scope.managedSystemIds.length === 0) return 0;
  return db.execute(sql`SELECT count(*) FROM child.items`);
}
const bucket = { current: undefined };
const readRows = () => (bucket.current ??= loadRows());
export function register(app) {
  app.get('/clusters', () => count(scopeOf(readRows)));
}
""", [("app.get", "GET", "/clusters")])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]], ["/clusters"])

    def test_mixed_opaque_alternative_does_not_open_an_unselected_side(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/and', async () => { const row = await db.select().from(items); return row && await db.execute(sql`SELECT 1 FROM app.people`); });
  app.get('/or', async () => { const row = await db.select().from(items); return row.id === null || await db.execute(sql`SELECT 1 FROM app.people`); });
  app.get('/unknown-and', async () => unknown() && await db.execute(sql`SELECT 1 FROM app.people`));
  app.get('/opaque-or-data', async () => (flag ? unknown() : await db.select().from(items)) && await db.execute(sql`SELECT 1 FROM app.people`));
  app.get('/opaque-or-false', async () => (flag ? unknown() : false) && await db.execute(sql`SELECT 1 FROM app.people`));
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("and", "or", "unknown-and", "opaque-or-data", "opaque-or-false")])
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]], ["/and", "/or", "/opaque-or-data"])

    def test_unresolved_nullish_is_not_runtime_data(self):
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/wrapped', async () => (unknown() ?? false) && await db.execute(sql`SELECT 1 FROM app.people`));
  app.get('/mode', async () => { const mode = unknown() ?? null; if (mode) return db.select().from(people); });
}
""", [("app.get('/wrapped'", "GET", "/wrapped"), ("app.get('/mode'", "GET", "/mode")])
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])

    def test_unproven_nullish_fallback_does_not_apply_its_assignment(self):
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/assign', () => { let ok = false; unknown() ?? (ok = true); if (ok) return db.select().from(people); });
}
""", [("app.get('/assign'", "GET", "/assign")])
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])

    def test_runtime_data_nullish_fallback_records_the_read(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/data-fallback', async () => { const [row] = await db.select().from(items); return row.cached ?? await db.select().from(people); });
  app.get('/if-null', async () => { const [row] = await db.select().from(items); if (row.cached == null) return db.select().from(people); });
}
""", [("app.get('/data-fallback'", "GET", "/data-fallback"), ("app.get('/if-null'", "GET", "/if-null")])
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]], ["/data-fallback", "/if-null"])

    def test_exclusive_pushes_do_not_prove_a_combined_length(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { people } from '../../db/schema/parent.js';
function union() {
  const parts = [sql`SELECT 1`];
  if (flag) parts.push(sql`SELECT 1 FROM app.people`);
  else parts.push(sql`SELECT 1 FROM child.items`);
  return db.execute(sql`SELECT * FROM (${sql.join(parts, sql` UNION ALL `)}) AS q`);
}
export function register(app) {
  app.get('/never', () => { const xs = []; if (flag) xs.push('a'); else xs.push('b'); if (xs.length === 2) return db.select().from(people); });
  app.get('/union', () => union());
}
""", [("app.get('/never'", "GET", "/never"), ("app.get('/union'", "GET", "/union")])
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]], ["/union"])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]], ["/union"])

    def test_call_initialized_spread_evaluates_a_proven_condition(self):
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/spread', async () => { function makeConfig() { return { on: false }; } const cfg = makeConfig(); const viaSpread = { ...(cfg.on ? { flag: true } : {}) }; if (viaSpread.flag) return db.select().from(people); });
  app.get('/plain', async () => { function makeConfig() { return { on: false }; } const cfg = makeConfig(); const plain = cfg.on ? { flag: true } : {}; if (plain.flag) return db.select().from(people); });
  app.get('/direct', async () => { function makeConfig() { return { on: false }; } const cfg = makeConfig(); if (cfg.on) return db.select().from(people); });
  app.get('/evaluated', async () => { function makeConfig() { return { on: true }; } const cfg = makeConfig(); const viaSpread = { ...(cfg.on ? { flag: false } : { flag: true }) }; if (viaSpread.flag) return db.select().from(people); });
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("spread", "plain", "direct", "evaluated")])
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])

    def test_optional_call_on_an_unresolved_receiver_is_not_nullish(self):
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/opt-call', async () => unknown()?.() ?? await db.select().from(people));
  app.get('/opt-method', async () => unknown()?.read() ?? await db.select().from(people));
  app.get('/plain', async () => unknown() ?? await db.select().from(people));
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("opt-call", "opt-method", "plain")])
        self.assertEqual(catalog["tables"]["app.people"]["apis"], [])

    def test_call_on_a_choice_keeps_known_fields_of_the_holding_object(self):
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function register(app) {
  app.get('/tokens', async (req) => { const expiry = (v) => (v ? new Date(v) : null); const issue = (input) => { if (input.expiresAt && input.expiresAt.getTime() <= Date.now()) throw new Error('past'); if (input.kind === 'service') throw new Error('service'); return db.select().from(people); }; return issue({ kind: 'personal', expiresAt: expiry(req.body.expiresAt) }); });
}
""", [("app.get('/tokens'", "GET", "/tokens")])
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]], ["/tokens"])

    def test_concrete_map_of_a_proven_empty_array_skips_the_query(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
function count(ids) {
  if (ids.length === 0) return 0;
  return db.execute(sql`SELECT count(*) FROM child.items`);
}
export function register(app) {
  app.get('/empty', () => count([].map((row) => row.id)));
  app.get('/filled', async () => { const visible = []; for (const row of await loadRows()) if (row.allow) visible.push(row); return count(visible.map((row) => row.id)); });
}
""", [("app.get('/empty'", "GET", "/empty"), ("app.get('/filled'", "GET", "/filled")])
        self.assertEqual([row["route"] for row in catalog["tables"]["child.items"]["apis"]], ["/filled"])

    def test_unresolved_dispatch_does_not_emit_either_write(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
import { resolveAction } from './outside-trace.js';
export function register(app) {
  app.post('/choose', () => { if (resolveAction() === 'delete') return db.delete(items); return db.insert(items); });
}
""", [("app.post", "POST", "/choose")])
        self.assertEqual(catalog["tables"]["child.items"]["apis"], [])
        self.assertEqual(catalog["route_trace"]["skipped"], {"unresolved_call_or_branch": 1})

    def test_uninvoked_closures_and_unexecuted_sql_do_not_emit_queries(self):
        catalog = self.trace_fixture("""\
import { items } from '../../db/schema/child.js';
function createService() {
  db.insert(items);
  return { read: () => db.select().from(items) };
}
export function register(app) {
  const service = createService();
  app.get('/reference', () => ({ read: service.read, query: sql`SELECT * FROM child.items` }));
}
""", [("app.get", "GET", "/reference")])
        self.assertEqual(catalog["tables"]["child.items"]["apis"], [])

    def test_boot_config_fallback_keeps_both_sides_and_other_spreads_stay_evaluated(self):
        entry = "apps/platform-api/src/index.ts"
        mounts = {
            SERVER: """
import Fastify from 'fastify';
import { drizzle } from 'drizzle-orm/node-postgres';
import { register } from './modules/example/routes.js';
export function buildServer(opts) {
  const app = Fastify();
  const db = drizzle({});
  app.register(register, { db, enabled: opts.enabled, other: opts.other });
}
""",
            entry: """
import { buildServer } from './server.js';
import { loadMenuDeclarationSetup } from './menu-declarations.js';
function configure(value) { return value; }
const menuDeclarations = loadMenuDeclarationSetup();
const other = configure({
  ...(menuDeclarations ? { enabled: true } : {}),
});
const app = buildServer({
  ...(menuDeclarations ? { enabled: menuDeclarations.enabled } : {}),
  other,
});
""",
        }
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
import { loadMenuDeclarationSetup } from '../../../menu-declarations.js';
export function register(app, opts) {
  app.get('/absent', () => { if (opts.enabled) return; return opts.db.select().from(people); });
  app.get('/present', () => { if (!opts.enabled) return; return opts.db.select().from(people); });
  app.get('/local', () => { const box = { ...(loadMenuDeclarationSetup() ? { enabled: true } : {}) }; if (box.enabled) return opts.db.select().from(people); });
  app.get('/proven', () => { const on = false; const box = { ...(on ? { enabled: true } : {}) }; if (box.enabled) return opts.db.select().from(people); });
  app.get('/other', () => { if (opts.other.enabled) return opts.db.select().from(people); });
}
""", [(f"app.get('/{name}'", "GET", f"/{name}") for name in ("absent", "present", "local", "proven", "other")],
            mounts=mounts)
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]], ["/absent", "/present"])
        self.assertEqual(catalog["route_trace"]["skipped"], {"no_table_operation": 1, "unresolved_call_or_branch": 2})

    def test_shared_setup_survives_boot_forks_on_every_mount_and_reports_overrun(self):
        entry = "apps/platform-api/src/index.ts"
        depth = 14
        chain = "\n  ".join(
            ["const step0 = opts.flag ? { db } : { db };"]
            + [f"const step{index} = opts.flag ? step{index - 1} : step{index - 1};" for index in range(1, depth)]
        )
        burn = "\n  ".join(["x = x + 1;"] * 4500)
        mounts = {
            SERVER: f"""
import Fastify from 'fastify';
import {{ drizzle }} from 'drizzle-orm/node-postgres';
import {{ readRoutes }} from './modules/example/routes.js';
function burn() {{
  let x = 0;
  {burn}
  return x;
}}
export function buildServer(opts) {{
  const app = Fastify();
  const db = drizzle({{}});
  {chain}
  app.register(readRoutes, {{ prefix: '/a', via: step{depth - 1}.db, db: step{depth - 1}.db }});
  app.register(readRoutes, {{ prefix: '/b', via: step{depth - 1}.db, db: step{depth - 1}.db }});
  app.register(readRoutes, {{ prefix: '/c', via: step{depth - 1}.db, db: step{depth - 1}.db }});
  app.register(readRoutes, {{ prefix: '/over', extra: burn(), db }});
  app.register(readRoutes, {{ extra: burn(), prefix: '/late', db }});
  app.register(burn() ? readRoutes : readRoutes, {{ prefix: '/plugin', db }});
  (burn() ? app : app).register(readRoutes, {{ prefix: '/recv', db }});
}}
""",
            entry: """
import { buildServer } from './server.js';
import { loadMenuDeclarationSetup } from './menu-declarations.js';
const menuDeclarations = loadMenuDeclarationSetup();
const app = buildServer({
  ...(menuDeclarations ? { flag: menuDeclarations.flag } : {}),
});
""",
        }
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function readRoutes(app, opts) {
  app.get('/people', () => opts.db.select().from(people));
  app.post('/api/v1/menu-query', () => {});
  app.register(childRoutes, { prefix: '/child' });
}
export function childRoutes(app, opts) {
  app.get('/kid', () => opts.db.select().from(people));
}
""", [("app.get('/people'", "GET", f"/{name}/people") for name in ("a", "b", "c", "over", "late", "plugin", "recv")]
            + [("app.get('/kid'", "GET", "/late/kid"),
               ("app.post('/api/v1/menu-query'", "POST", "/api/v1/menu-query")],
            mounts=mounts)
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]],
                         ["/a/people", "/b/people", "/c/people"])
        self.assertEqual(catalog["route_trace"]["skipped"], {"analysis_budget": 5, "menu_dispatch": 1})
        self.assertNotIn("analysis_budget", catalog["route_trace"]["partial"])

    def test_setup_cache_does_not_keep_a_later_property_write(self):
        mounts = {SERVER: """
import Fastify from 'fastify';
import { drizzle } from 'drizzle-orm/node-postgres';
import { register } from './modules/example/routes.js';
export function buildServer() {
  const app = Fastify();
  const db = drizzle({});
  const holder = { on: true };
  const mid = { holder };
  const deps = { holder };
  const wrapped = { mid };
  app.register(register, { prefix: '/before', db, deps, wrapped });
  holder.on = false;
  app.register(register, { prefix: '/after', db, deps, wrapped });
}
"""}
        catalog = self.trace_fixture("""\
import { people } from '../../db/schema/parent.js';
export function register(app, opts) {
  app.get('/later-write', () => opts.deps.holder.on ? opts.db.select().from(people) : 0);
  app.get('/wrapped', () => opts.wrapped.mid.holder.on ? opts.db.select().from(people) : 0);
}
""", [("app.get('/later-write'", "GET", "/before/later-write"),
      ("app.get('/wrapped'", "GET", "/before/wrapped"),
      ("app.get('/later-write'", "GET", "/after/later-write"),
      ("app.get('/wrapped'", "GET", "/after/wrapped")],
            mounts=mounts)
        self.assertEqual([row["route"] for row in catalog["tables"]["app.people"]["apis"]],
                         ["/before/later-write", "/before/wrapped"])
        self.assertEqual(catalog["route_trace"]["skipped"], {"unresolved_call_or_branch": 2})

    def test_sql_extraction_ignores_non_operation_names_and_resolves_views(self):
        sql = """SELECT 'JOIN app.decoy' AS "JOIN app.quoted_decoy" FROM "App" . "report.view"
                 JOIN app.people p ON true -- FROM app.comment
                 /* JOIN app.block_comment */ WHERE p.name = 'app.name'"""
        self.assertEqual(list(sql_operation_tables(sql, {"App.report.view": "app.reports"})),
                         ["app.reports", "app.people"])

    def test_sql_relation_positions_exclude_distinct_and_function_expression_operands(self):
        sql = """SELECT app.x IS DISTINCT FROM app.items,
                        app.y IS NOT DISTINCT FROM app.people,
                        EXTRACT(YEAR FROM app.created),
                        SUBSTRING(app.name FROM app.offset)
                 FROM another.table AS app
                 WHERE EXISTS (SELECT 1 FROM app.real_items)"""
        self.assertEqual(list(sql_operation_tables(sql, {})), ["another.table", "app.real_items"])
        self.assertEqual(list(sql_operation_tables("INSERT INTO app.items (id) VALUES (1)", {})),
                         ["app.items"])

    def test_output_check_refuses_extra_files_and_reports_drift(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            expected = {"index.mdx": "expected"}
            (out / "local.md").write_text("preserve")
            self.assertIn("unexpected file", write_or_check(expected, out, check=False, label="database")[0])
            self.assertFalse((out / "index.mdx").exists())
            (out / "local.md").unlink()
            self.assertEqual(write_or_check(expected, out, check=False, label="database"), [])
            (out / "index.mdx").write_text("drift")
            self.assertIn("database drift", write_or_check(expected, out, check=True, label="database")[0])
            self.assertEqual((out / "index.mdx").read_text(), "drift")
