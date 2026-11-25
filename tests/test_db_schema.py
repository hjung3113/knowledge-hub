"""Fixtures for the Drizzle database reference collector."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from automation.collectors._db_migrations import apply_migrations
from automation.collectors.db_schema import (
    FINDINGS_MODULE, MODULE_ROOT, cross_check, migration_mentions, parse_tables, rebuild_reverse_references, trace_finding_apis,
)
from automation.collectors.db_schema_docs import cross_schema_counts, cross_schema_diagram
from automation.collectors.glossary import write_or_check


SCHEMA = "apps/platform-api/src/db/schema/"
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
const handler = (opts: Options) => opts.findingsService.read();
""",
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
import { people as persons } from '../../db/schema/parent.js';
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
        trace_finding_apis({"tables": tables}, routes, files)
        for key in ("finding.items", "finding.people"):
            row, = tables[key]["apis"]
            self.assertEqual(row["route"], "/inventory")
            self.assertEqual(row["handler"]["path"], routes_file)
            self.assertEqual([Path(step["path"]).name for step in row["chain"]],
                             ["service.ts", "evidence.ts", "inventory.ts", "inventory.ts", "repo.ts"])
            self.assertEqual(row["operation"], dict(path=FINDINGS_MODULE + "repo.ts", line=4, end_line=5))
        self.assertEqual(tables["finding.extras"]["apis"], [])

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
