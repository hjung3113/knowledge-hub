import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from automation.collectors._git import TreeBlob, read_tree_blobs  # noqa: E402
from automation.collectors.bundle import check_bundle, export_bundle  # noqa: E402
from automation.collectors.snapshot import (  # noqa: E402
    build_component_props_snapshot,
    build_db_views_snapshot,
    collect_snapshots,
    dump_json,
)
from validate_contracts import may_send_to_external_provider  # noqa: E402


def _init_temp_repo(repo_dir: Path, *, with_view_changes: bool = False) -> str:
    def git(*args: str, input_bytes: bytes | None = None) -> str:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), *args],
            input=input_bytes,
            capture_output=True,
            check=True,
        )
        return proc.stdout.decode("utf-8").strip()

    subprocess.run(["git", "init", str(repo_dir)], capture_output=True, check=True)
    git("config", "user.name", "Test User")
    git("config", "user.email", "test@example.invalid")

    files = {
        "apps/platform-api/src/db/schema/finding.ts": (
            "import { pgSchema, uuid } from 'drizzle-orm/pg-core';\n"
            "export const findingSchema = pgSchema('finding');\n"
            "export const findings = findingSchema.table('findings', { id: uuid('id') });\n"
        ),
        "apps/platform-api/migrations/0001_init.sql": (
            "-- CREATE VIEW ignored.comment_view AS SELECT 1;\n"
            "CREATE VIEW \"core\".\"temp_view\" AS SELECT 1;\n"
            "CREATE OR REPLACE VIEW core.entity_links_app AS\n"
            "  SELECT 1 AS id;\n"
        ),
        "apps/platform-api/migrations/0002_drop.sql": (
            "DROP VIEW IF EXISTS core.temp_view;\n"
            "SELECT 'CREATE VIEW ignored.in_string AS SELECT 1';\n"
        ),
        "apps/platform-api/src/server.ts": (
            "import { prefixedRoutes } from './modules/prefixed/index.js';\n"
            "export const API_PREFIX = '/api/v1';\n"
            "await app.register(prefixedRoutes, { prefix: API_PREFIX });\n"
        ),
        "apps/platform-api/src/modules/prefixed/index.ts": (
            "export { prefixedRoutes } from './routes.js';\n"
        ),
        "apps/platform-api/src/modules/prefixed/routes.ts": (
            "export const prefixedRoutes = async (app) => {\n"
            "  app.get('/ping', async () => ({ ok: true }));\n"
            "};\n"
        ),
        "apps/platform-api/src/modules/findings/routes.ts": (
            "export const findingsRoutes = async (app) => {\n"
            "  app.route({\n"
            "    method: 'GET',\n"
            "    url: '/findings',\n"
            "    handler: async () => [],\n"
            "  });\n"
            "  for (const action of ['open', 'close'] as const) {\n"
            "    app.post(`/findings/:id/${action}`, async () => ({}));\n"
            "  }\n"
            "  app.get(dynamicPath(), async () => ({}));\n"
            "};\n"
        ),
        "packages/sdk/contract-schemas/endpoints.json": json.dumps([
            {"id": "home.notices", "menuId": "home", "permission": "notice:view"},
        ]),
        "packages/sdk/ui/src/SampleCard.tsx": (
            "import type * as React from 'react';\n"
            "export interface SampleCardProps extends Omit<React.HTMLAttributes<HTMLDivElement>, 'title'> {\n"
            "  /** Card heading text. */\n"
            "  title: string;\n"
            "  tone?: 'info' | 'warn';\n"
            "}\n"
            "export function SampleCard({ title, tone = 'info' }: SampleCardProps) {\n"
            "  return null;\n"
            "}\n"
        ),
    }
    if with_view_changes:
        files.update({
            "apps/platform-api/migrations/0003_rename.sql": (
                'ALTER VIEW IF EXISTS "core".entity_links_app RENAME TO "Links v2";\n'
                'CREATE MATERIALIZED VIEW core.summary AS SELECT 1;\n'
                'ALTER MATERIALIZED VIEW core.summary RENAME TO "Summary";\n'
            ),
            "apps/platform-api/migrations/0004_move.sql": (
                '-- ALTER VIEW core."Links v2" SET SCHEMA ignored;\n'
                'ALTER VIEW core."Links v2" SET SCHEMA "Read Models";\n'
                'ALTER MATERIALIZED VIEW IF EXISTS core."Summary" SET SCHEMA reporting;\n'
                'ALTER VIEW "Read Models"."Links v2" RENAME COLUMN id TO item_id;\n'
            ),
            "apps/platform-api/migrations/0005_unresolved.sql": (
                'ALTER VIEW IF EXISTS core.missing RENAME TO stray;\n'
                "DO LANGUAGE plpgsql $changes$ BEGIN\n"
                "  EXECUTE format('ALTER VIEW core.%I RENAME TO %I', old_view, new_view);\n"
                "  EXECUTE 'ALTER MATERIALIZED VIEW reporting.\"Summary\" SET SCHEMA ' || target_schema;\n"
                "  EXECUTE 'ALTER VIEW ' || quote_ident(old_view) || ' RENAME TO known_target';\n"
                "  -- EXECUTE 'ALTER VIEW core.fake RENAME TO another_fake';\n"
                "END $changes$;\n"
                "SELECT 'ALTER VIEW core.fake RENAME TO another_fake';\n"
            ),
        })
    for rel, content in files.items():
        target = repo_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    # Binary file and symlink
    bin_path = repo_dir / "assets/logo.bin"
    bin_path.parent.mkdir(parents=True, exist_ok=True)
    bin_path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    os.symlink("apps/platform-api/src/server.ts", repo_dir / "SERVER_LINK.ts")

    git("add", "-A")
    git("commit", "-m", "initial fixture commit")
    return git("rev-parse", "HEAD")


TS_PARSER = Path(__file__).resolve().parents[1] / "apps/docs/node_modules/typescript/lib/typescript.js"
NEEDS_TS_PARSER = unittest.skipUnless(
    TS_PARSER.is_file(),
    "component-props extraction needs the pinned TypeScript parser: run `npm ci` in apps/docs",
)


def _write_raw_storybook(path: Path) -> None:
    raw = {
        "v": 5,
        "entries": {
            "sample-button--docs": {
                "id": "sample-button--docs",
                "type": "docs",
                "title": "Sample/Button",
            },
        },
    }
    path.write_text(json.dumps(raw), encoding="utf-8")


class SnapshotAndBundleTests(unittest.TestCase):
    def test_unresolved_view_snapshot_hashes_entire_statements(self):
        static = 'ALTER VIEW core.missing RENAME TO "new;name";'
        move = 'ALTER MATERIALIZED VIEW core.missing SET SCHEMA "new  schema";'
        dynamic = """DO LANGUAGE plpgsql $body$ BEGIN
  EXECUTE format('ALTER VIEW core.%I RENAME TO %I', 'old;view', 'new  name');
END $body$;"""
        path = "apps/platform-api/migrations/0001_change.sql"

        def hashes(sql):
            data = sql.encode("utf-8")
            blob = TreeBlob(path, "", "100644", len(data), data, False, False, sql.count("\n"))
            snapshot = build_db_views_snapshot({path: blob}, "example/platform", "a" * 40)
            changes = snapshot["unresolved"]
            self.assertEqual([change["kind"] for change in changes], ["rename", "set_schema", "dynamic_alter"])
            for change in changes:
                self.assertRegex(change.get("content_hash", ""), r"^sha256:[a-f0-9]{64}$")
            return [change["content_hash"] for change in changes]

        sql = "\n".join((static, move, dynamic))
        original = hashes(sql)
        self.assertEqual(hashes(sql), original)
        formatted = sql.replace("VIEW core.missing", "VIEW /* comment */  core.missing")
        formatted = formatted.replace("  EXECUTE", "  -- comment\n\tEXECUTE").removesuffix(";")
        self.assertEqual(hashes(formatted), original)
        self.assertEqual(hashes(sql + "\nSELECT 1;"), original)
        for index, (before, after) in enumerate((
            ('"new;name"', '"new;other"'),
            ('"new  schema"', '"new schema"'),
            ("'new  name'", "'new name'"),
        )):
            with self.subTest(before=before):
                changed = hashes(sql.replace(before, after))
                self.assertNotEqual(changed[index], original[index])
                self.assertEqual(changed[:index] + changed[index + 1:], original[:index] + original[index + 1:])

    @NEEDS_TS_PARSER
    def test_synthetic_detail_drawer_preserves_variant_requirements(self):
        # Synthetic TypeScript, with one omitted prop and two explicit never declarations.
        source = """type DetailDrawerProps = { onClose: () => void } & (
  | { missing?: false; id?: string; title?: string; tabs: string[]; header?: string }
  | { missing: true; id: string; title?: never; tabs?: never }
);
export function DetailDrawer(props: DetailDrawerProps) { return null; }
"""
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", """
                import { readFileSync } from 'node:fs';
                import { extractComponentFromText } from './automation/collectors/_component_props.mjs';
                const entry = extractComponentFromText(readFileSync(0, 'utf8'), {
                  name: 'DetailDrawer', package: 'synthetic', source_path: 'DetailDrawer.tsx',
                  props_type: 'DetailDrawerProps',
                });
                console.log(JSON.stringify(entry));
            """],
            cwd=ROOT, input=source, text=True, capture_output=True, check=True,
        )
        component = json.loads(proc.stdout)
        self.assertEqual(component.get("variants"), [
            {"label": "missing?: false", "line": 2},
            {"label": "missing: true", "line": 3},
        ])
        props = {prop["name"]: prop for prop in component["props"]}
        for name, normal, missing, missing_line in (
            ("tabs", "required", "forbidden", 3),
            ("id", "optional", "required", 3),
            ("title", "optional", "forbidden", 3),
            ("header", "optional", "forbidden", None),
        ):
            with self.subTest(prop=name):
                self.assertEqual(props[name]["variants"], [
                    {"label": "missing?: false", "status": normal, "line": 2},
                    {"label": "missing: true", "status": missing, "line": missing_line},
                ])
        self.assertEqual(props["onClose"], {
            "name": "onClose", "optional": False, "type": "() => void", "line": 1,
        })

    @NEEDS_TS_PARSER
    def test_snapshot_collection_is_deterministic_and_extracts_all_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo_dir = tmp_path / "repo"
            repo_dir.mkdir()
            sha = _init_temp_repo(repo_dir, with_view_changes=True)
            raw_sb = tmp_path / "sb.raw.json"
            _write_raw_storybook(raw_sb)
            comp_spec = tmp_path / "components.json"
            comp_spec.write_text(json.dumps({
                "repository": "hjung3113/analytics-platform",
                "revision": sha,
                "components": [
                    {
                        "name": "SampleCard",
                        "package": "@ap/ui",
                        "source_path": "packages/sdk/ui/src/SampleCard.tsx",
                        "props_type": "SampleCardProps",
                    },
                ],
            }), encoding="utf-8")

            out_a = tmp_path / "snap-a"
            out_b = tmp_path / "snap-b"
            for out in (out_a, out_b):
                collect_snapshots(
                    repo_dir,
                    "hjung3113/analytics-platform",
                    sha,
                    out,
                    storybook_index=raw_sb,
                    storybook_fetched_at="2026-11-25T00:00:00Z",
                    storybook_deployment="12345",
                    components_spec=comp_spec,
                )

            # Byte-identical reproducibility
            for filename in (
                "git-tree.json",
                "routes.json",
                "db-views.json",
                "endpoints.json",
                "db-tables.json",
                "component-props.json",
                "storybook-index.json",
                "storybook-index.raw.json",
            ):
                self.assertEqual((out_a / filename).read_bytes(), (out_b / filename).read_bytes(), filename)

            comp_props = json.loads((out_a / "component-props.json").read_text())
            self.assertEqual(comp_props["snapshot"]["kind"], "component_props")
            self.assertEqual(comp_props["components"][0]["export_line"], 7)
            self.assertEqual(
                comp_props["components"][0]["inherited"],
                ["Omit<React.HTMLAttributes<HTMLDivElement>, 'title'>"],
            )
            props_by_name = {p["prop"]: p for p in comp_props["props"]}
            self.assertEqual(props_by_name["title"]["jsdoc"], "Card heading text.")
            self.assertFalse(props_by_name["title"]["optional"])
            self.assertNotIn("default", props_by_name["title"])
            self.assertEqual(props_by_name["tone"]["default"], "\"info\"")
            self.assertTrue(props_by_name["tone"]["optional"])

            git_tree = json.loads((out_a / "git-tree.json").read_text())
            by_path = {e["path"]: e for e in git_tree["entries"]}
            self.assertTrue(by_path["SERVER_LINK.ts"]["is_symlink"])
            self.assertNotIn("line_count", by_path["SERVER_LINK.ts"])
            self.assertTrue(by_path["assets/logo.bin"]["is_binary"])
            self.assertNotIn("line_count", by_path["assets/logo.bin"])
            self.assertEqual(by_path["apps/platform-api/src/db/schema/finding.ts"]["line_count"], 3)

            views = json.loads((out_a / "db-views.json").read_text())
            self.assertEqual(
                views["views"],
                [
                    {"schema": "Read Models", "view": "Links v2",
                     "locator": "apps/platform-api/migrations/0004_move.sql#L2"},
                    {"schema": "reporting", "view": "Summary",
                     "locator": "apps/platform-api/migrations/0004_move.sql#L3"},
                ],
            )
            self.assertEqual(
                [{key: value for key, value in change.items() if key != "content_hash"}
                 for change in views["unresolved"]],
                [
                    {"file": "apps/platform-api/migrations/0005_unresolved.sql", "line": 1,
                     "kind": "rename", "source": {"schema": "core", "view": "missing"},
                     "target": {"schema": "core", "view": "stray"}},
                    {"file": "apps/platform-api/migrations/0005_unresolved.sql", "line": 2,
                     "kind": "dynamic_alter", "source": {"schema": "core"}},
                    {"file": "apps/platform-api/migrations/0005_unresolved.sql", "line": 2,
                     "kind": "dynamic_alter", "source": {"schema": "reporting", "view": "Summary"}},
                    {"file": "apps/platform-api/migrations/0005_unresolved.sql", "line": 2,
                     "kind": "dynamic_alter", "target": {"view": "known_target"}},
                ],
            )

            routes = json.loads((out_a / "routes.json").read_text())
            route_pairs = {(r["method"], r["path"]) for r in routes["routes"]}
            self.assertEqual(route_pairs, {
                ("GET", "/findings"),
                ("POST", "/findings/:id/open"),
                ("POST", "/findings/:id/close"),
                ("GET", "/api/v1/ping"),
            })
            self.assertEqual(routes["snapshot"]["parsed_registrations"], 3)
            self.assertEqual(routes["snapshot"]["unparsed_registrations"], 1)
            self.assertEqual(len(routes["unparsed"]), 1)
            self.assertEqual(
                routes["unparsed"][0]["locator"],
                "apps/platform-api/src/modules/findings/routes.ts#L10-L10",
            )

    @NEEDS_TS_PARSER
    def test_bundle_export_check_and_policy_classification(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo_dir = tmp_path / "repo"
            repo_dir.mkdir()
            sha = _init_temp_repo(repo_dir)
            raw_sb = tmp_path / "sb.raw.json"
            _write_raw_storybook(raw_sb)
            comp_spec = tmp_path / "components.json"
            comp_spec.write_text(json.dumps({
                "repository": "hjung3113/analytics-platform",
                "revision": sha,
                "components": [
                    {
                        "name": "SampleCard",
                        "package": "@ap/ui",
                        "source_path": "packages/sdk/ui/src/SampleCard.tsx",
                        "props_type": "SampleCardProps",
                    },
                ],
            }), encoding="utf-8")
            snaps = tmp_path / "snaps"
            collect_snapshots(
                repo_dir,
                "hjung3113/analytics-platform",
                sha,
                snaps,
                storybook_index=raw_sb,
                storybook_fetched_at="2026-11-25T00:00:00Z",
                storybook_deployment="12345",
                components_spec=comp_spec,
            )

            spec_path = tmp_path / "spec.json"
            spec = {
                "bundle_id": "test-finding-bundle",
                "target_doc_id": "features/finding",
                "repository": "hjung3113/analytics-platform",
                "revision": sha,
                "locators": [
                    {
                        "ref": "schema-line",
                        "kind": "git",
                        "path": "apps/platform-api/src/db/schema/finding.ts",
                        "start_line": 2,
                        "end_line": 3,
                    },
                    {
                        "ref": "schema-whole",
                        "kind": "git",
                        "path": "apps/platform-api/src/db/schema/finding.ts",
                    },
                    {"ref": "finding-route", "kind": "route", "method": "GET", "path": "/findings"},
                    {"ref": "finding-table", "kind": "db_table", "schema": "finding", "table": "findings"},
                    {"ref": "entity-view", "kind": "db_view", "schema": "core", "view": "entity_links_app"},
                    {"ref": "ep", "kind": "endpoint", "endpoint_id": "home.notices"},
                    {"ref": "sb", "kind": "storybook", "story_id": "sample-button--docs"},
                    {"ref": "prop", "kind": "component_prop", "component": "SampleCard", "prop": "tone"},
                ],
            }
            spec_path.write_text(json.dumps(spec), encoding="utf-8")

            bundle_a = tmp_path / "bundle-a.json"
            bundle_b = tmp_path / "bundle-b.json"
            export_bundle(spec_path, repo_dir, snaps, bundle_a, collected_at="2026-11-25T00:00:00Z")
            export_bundle(spec_path, repo_dir, snaps, bundle_b, collected_at="2026-11-25T00:00:00Z")
            self.assertEqual(bundle_a.read_bytes(), bundle_b.read_bytes())

            exported = json.loads(bundle_a.read_text())
            self.assertTrue(may_send_to_external_provider(exported))
            by_ref = {s["ref"]: s for s in exported["sources"]}
            expected_lines = (
                b"export const findingSchema = pgSchema('finding');\n"
                b"export const findings = findingSchema.table('findings', { id: uuid('id') });\n"
            )
            self.assertEqual(
                by_ref["schema-line"]["content_hash"],
                "sha256:" + hashlib.sha256(expected_lines).hexdigest(),
            )
            self.assertEqual(
                by_ref["schema-line"]["locator"],
                "apps/platform-api/src/db/schema/finding.ts#L2-L3",
            )
            self.assertEqual(check_bundle(bundle_a, repo_dir, snaps, spec_path=spec_path), [])

            # --check fails on hash drift
            tampered_hash = json.loads(bundle_a.read_text())
            tampered_hash["sources"][0]["content_hash"] = "sha256:" + "f" * 64
            tampered_path = tmp_path / "tampered.json"
            tampered_path.write_text(json.dumps(tampered_hash), encoding="utf-8")
            issues = check_bundle(tampered_path, repo_dir, snaps)
            self.assertTrue(any("content_hash drift" in issue for issue in issues), issues)

            # --check fails on locator drift
            tampered_loc = json.loads(bundle_a.read_text())
            tampered_loc["sources"][2]["locator"] = "stale/routes.ts#L1"
            tampered_path.write_text(json.dumps(tampered_loc), encoding="utf-8")
            issues = check_bundle(tampered_path, repo_dir, snaps)
            self.assertTrue(any("locator drift" in issue for issue in issues), issues)

            # Non-allowlisted repository gets classification 'unknown' and gate denies it
            snaps_other = tmp_path / "snaps-other"
            collect_snapshots(repo_dir, "other-org/private-repo", sha, snaps_other)
            other_spec = {
                "bundle_id": "other-bundle",
                "target_doc_id": "features/other",
                "repository": "other-org/private-repo",
                "revision": sha,
                "locators": [
                    {"ref": "schema-whole", "kind": "git", "path": "apps/platform-api/src/db/schema/finding.ts"},
                ],
            }
            other_spec_path = tmp_path / "other-spec.json"
            other_spec_path.write_text(json.dumps(other_spec), encoding="utf-8")
            other_bundle_path = tmp_path / "other-bundle.json"
            other_bundle = export_bundle(
                other_spec_path, repo_dir, snaps_other, other_bundle_path,
                collected_at="2026-11-25T00:00:00Z",
            )
            self.assertEqual(other_bundle["sources"][0]["classification"], "unknown")
            self.assertFalse(may_send_to_external_provider(other_bundle))

            # Unresolved locator fails export
            bad_spec = dict(spec, locators=[{"ref": "bad", "kind": "route", "method": "GET", "path": "/nope"}])
            bad_spec_path = tmp_path / "bad-spec.json"
            bad_spec_path.write_text(json.dumps(bad_spec), encoding="utf-8")
            with self.assertRaises(ValueError):
                export_bundle(bad_spec_path, repo_dir, snaps, tmp_path / "bad.json")


class PlatformCheckoutTests(unittest.TestCase):
    PINNED_SHA = "5f443aeff4ab5bba800ba19374b51366f81b370d"

    @NEEDS_TS_PARSER
    @unittest.skipUnless(os.environ.get("KH_PLATFORM_CHECKOUT"), "KH_PLATFORM_CHECKOUT not set")
    def test_pinned_detail_drawer_preserves_variants_and_other_components(self):
        repo_dir = Path(os.environ["KH_PLATFORM_CHECKOUT"])
        spec = ROOT / "atlas/specs/components.json"
        revision = json.loads(spec.read_text(encoding="utf-8"))["revision"]
        snapshot = build_component_props_snapshot(
            repo_dir, read_tree_blobs(repo_dir, revision), "hjung3113/analytics-platform",
            revision, spec,
        )
        components = {component["name"]: component for component in snapshot["components"]}
        variants = components["DetailDrawer"]["variants"]
        self.assertEqual([variant["label"] for variant in variants], ["missing?: false", "missing: true"])
        props = {row["prop"]: row for row in snapshot["props"] if row["component"] == "DetailDrawer"}
        for name, normal, missing in (
            ("tabs", "required", "forbidden"),
            ("id", "optional", "required"),
            ("title", "optional", "forbidden"),
        ):
            with self.subTest(prop=name):
                self.assertEqual(props[name]["variants"], [
                    dict(variants[0], status=normal),
                    dict(variants[1], status=missing),
                ])

        # Digests of the component metadata and prop rows as serialized before union extraction.
        for name, digest in (
            ("Callout", "17110998ffba9445e578450e28515e1a6896512b8560af64091637429c9cf5b3"),
            ("DetailPanelSectionNav", "9fc970d6a50cd5b8c471f359f8ecb2d6e8bed26bf8ae18f98eb61d94ae92357c"),
            ("ObjectRow", "86836afcecdec071425be8f9af88321b35b1738c213cede5993cd824d7cf5804"),
            ("PermissionBlockedPanel", "9172179e492a9fced0e81b9368757e2ab767d352bc3f281e8b2374e2265a4203"),
        ):
            with self.subTest(component=name):
                rows = [components[name], *(row for row in snapshot["props"] if row["component"] == name)]
                self.assertEqual(hashlib.sha256(dump_json(rows).encode()).hexdigest(), digest)
        committed = ROOT / "atlas/snapshots/analytics-platform/component-props.json"
        self.assertEqual(dump_json(snapshot), committed.read_text(encoding="utf-8"))

    @unittest.skipUnless(os.environ.get("KH_PLATFORM_CHECKOUT"), "KH_PLATFORM_CHECKOUT not set")
    def test_real_platform_checkout_reproduces_fixtures_and_exports_finding_bundle(self):
        repo_dir = Path(os.environ["KH_PLATFORM_CHECKOUT"])
        fixtures = ROOT / "tests/fixtures/snapshots/analytics-platform"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snaps = tmp_path / "snaps"
            collect_snapshots(
                repo_dir,
                "hjung3113/analytics-platform",
                self.PINNED_SHA,
                snaps,
                storybook_index=fixtures / "storybook-index.raw.json",
                storybook_fetched_at="2026-11-24T15:04:24Z",
                storybook_deployment="8030789776",
            )
            for name in ("endpoints.json", "db-tables.json", "storybook-index.json"):
                self.assertEqual(
                    json.loads((snaps / name).read_text()),
                    json.loads((fixtures / name).read_text()),
                    name,
                )

            routes = json.loads((snaps / "routes.json").read_text())
            route_keys = {(r["method"], r["path"], r["file"]) for r in routes["routes"]}
            for method, path in (("GET", "/findings"), ("GET", "/findings/:id"), ("PATCH", "/findings/:id")):
                self.assertIn((method, path, "apps/platform-api/src/modules/findings/routes.ts"), route_keys)

            views = json.loads((snaps / "db-views.json").read_text())
            self.assertIn(("core", "entity_links_app"), {(v["schema"], v["view"]) for v in views["views"]})

            spec = {
                "bundle_id": "finding-p1-smoke",
                "target_doc_id": "features/finding",
                "repository": "hjung3113/analytics-platform",
                "revision": self.PINNED_SHA,
                "locators": [
                    {"ref": "list-route", "kind": "route", "method": "GET", "path": "/findings"},
                    {"ref": "detail-route", "kind": "route", "method": "GET", "path": "/findings/:id"},
                    {"ref": "patch-route", "kind": "route", "method": "PATCH", "path": "/findings/:id"},
                    {"ref": "findings-table", "kind": "db_table", "schema": "finding", "table": "findings"},
                    {"ref": "entity-view", "kind": "db_view", "schema": "core", "view": "entity_links_app"},
                    {
                        "ref": "routes-file",
                        "kind": "git",
                        "path": "apps/platform-api/src/modules/findings/routes.ts",
                        "start_line": 88,
                        "end_line": 129,
                    },
                ],
            }
            spec_path = tmp_path / "finding-spec.json"
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            bundle_path = tmp_path / "finding-bundle.json"
            export_bundle(spec_path, repo_dir, snaps, bundle_path, collected_at="2026-11-25T00:00:00Z")
            self.assertEqual(check_bundle(bundle_path, repo_dir, snaps, spec_path=spec_path), [])
