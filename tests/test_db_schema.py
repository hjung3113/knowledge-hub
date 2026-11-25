"""Fixtures for the Drizzle database reference collector."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from automation.collectors.db_schema import (
    FINDINGS_MODULE, cross_check, migration_mentions, parse_tables, trace_finding_apis,
)
from automation.collectors.db_schema_docs import cross_schema_diagrams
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
        self.assertIn('child["child"] -->|2| app["app"]',
                      "\n".join(cross_schema_diagrams({"tables": self.tables, "schemas": self.schemas})))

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

    def test_route_trace_follows_service_and_alias_into_sql(self):
        files = {
            "routes.ts": "const handler = () => findingsService.read();",
            "service.ts": """\
import { makeService } from './method.js';
export function createFindingsService(deps) {
  return { ...makeService(deps) };
}
""",
            "method.ts": """\
import { getItems as readRows } from './repo.js';
export function makeService(deps) {
  async function read() {
    return readRows(deps);
  }
  return { read };
}
""",
            "repo.ts": """\
import { people as persons } from '../../db/schema/parent.js';
export async function getItems(db) {
  return db.execute(sql`SELECT * FROM child.items JOIN ${persons} ON true`);
}
""",
        }
        routes = [{"file": FINDINGS_MODULE + "routes.ts", "start_line": 1, "end_line": 1,
                   "method": "GET", "path": "/findings"}]
        trace_finding_apis({"tables": self.tables}, routes, files)
        for key in ("child.items", "app.people"):
            self.assertEqual([row["route"] for row in self.tables[key]["apis"]], ["/findings"])
        self.assertEqual(self.tables["app.extras"]["apis"], [])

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
