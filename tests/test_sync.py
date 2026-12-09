"""Deterministic sync, inert rendering and local-only publishing fixtures."""

import contextlib
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from automation.collectors.bundle import export_bundle, vc
from automation.collectors.db_schema import regenerate as regenerate_database_from_baseline
from automation.collectors.db_schema_docs import DOC_DIR as DATABASE_DOCS, mark_verified
from automation.collectors.glossary import main as glossary_main, parse_glossary, render_glossary_files
from automation.collectors.snapshot import collect_snapshots
from automation.render import escape_text, one_line, render_proposal
from automation.sync.artifacts import input_hash, validate_impact, write_json
from automation.sync.evidence import Evidence, bundles_in
from automation.sync.inspect import inspect as inspect_from_baseline
from automation.sync.pages import DOCS, index_refs
from automation.sync.publish import Runner, artifact_files, pr_body, publish
from scripts.validate_docs import validate


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "hjung3113/analytics-platform"
BATCH = "2026-11-25"
SNAPSHOTS = Path("atlas/snapshots/analytics-platform")
POLICY = Path("automation/policy/sources.json")
PLATFORM_MODEL = Path("atlas/models/platform/platform.c4")


def inspect(repo, repository, head, root, out, batch_date):
    return inspect_from_baseline(repo, repository, head, root, out, batch_date, directory_baseline=True)


def regenerate_database(*args, **kwargs):
    return regenerate_database_from_baseline(*args, directory_baseline=True, **kwargs)


def page_verification(root, name):
    matter = yaml.safe_load((root / DATABASE_DOCS / name).read_text().split("---", 2)[1])
    date = matter.get("verified_at")
    return matter["status"], date.isoformat() if date else None


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(root, message):
    git(root, "add", "-A")
    git(root, "-c", "user.name=Sync Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


def write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target


def policy(root):
    write_json(root / POLICY, {"default_classification": "unknown", "repositories": {REPOSITORY: "public"}})


def locator(ref, path, first=None, last=None):
    result = dict(ref=ref, kind="git", path=path)
    if first is not None:
        result["start_line"] = first
    if last is not None:
        result["end_line"] = last
    return result


class InspectTests(unittest.TestCase):
    def test_inspect_installs_parsers_when_any_input_requires_them(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/docs-sync.yml").read_text())
        steps = workflow["jobs"]["inspect"]["steps"]
        setup = next(step for step in steps if step.get("uses", "").startswith("actions/setup-node@"))
        install = next(step for step in steps if step.get("run") == "npm ci --ignore-scripts")
        for path in ("atlas/specs/database.json", SNAPSHOTS / "component-props.json", PLATFORM_MODEL,
                     DOCS / "features/test.mdx"):
            with self.subTest(input=path), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                write(root, path, "")
                for step in (setup, install):
                    condition = step["if"]
                    self.assertRegex(condition, r"^hashFiles\('[^']+'(?:, '[^']+')*\) != ''$")
                    patterns = re.findall(r"'([^']+)'", condition)
                    self.assertTrue(any(list(root.glob(pattern)) for pattern in patterns), condition)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.repo = self.path / "platform"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        self.hub = self.path / "hub"
        policy(self.hub)
        write(self.repo, "rename.ts", "prefix\nmove me\n" + "keep this line across the rename\n" * 30)
        write(self.repo, "edited.ts", "prefix\nedit me\nstay\ngone\nend\n")
        write(self.repo, "unchanged.ts", "stay\n")
        self.endpoint = "packages/sdk/contract-schemas/endpoints.json"
        write_json(self.repo / self.endpoint, [{"id": "find", "menuId": "menu", "permission": "read"}])
        self.base = commit(self.repo, "base")
        raw = self.path / "stories.json"
        write_json(raw, {"entries": {"test--default": {"id": "test--default", "type": "story", "title": "Test"}}})
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS,
                          storybook_index=raw, storybook_fetched_at="2026-11-24T00:00:00Z", storybook_deployment="1")
        write(self.hub, DOCS / "decisions-operations/index.mdx", "---\ntitle: 운영\nstatus: draft\n---\n")
        (self.repo / "rename.ts").rename(self.repo / "moved.ts")
        moved = self.repo / "moved.ts"
        moved.write_text("insert at start\n" + moved.read_text())
        write(self.repo, "edited.ts", "prefix\nnew version\nstay\nend\n")
        write_json(self.repo / self.endpoint, [{"id": "find", "menuId": "menu", "permission": "write"}])
        self.head = commit(self.repo, "change evidence (#5)")

        git(self.repo, "update-ref", "refs/remotes/origin/main", self.head)

    def spec(self, name, locators):
        write_json(self.hub / f"atlas/specs/{name}.json", {
            "bundle_id": name, "target_doc_id": f"features/{name}", "repository": REPOSITORY,
            "revision": self.base, "locators": locators,
        })

    def published_bundle(self, name):
        return export_bundle(self.hub / f"atlas/specs/{name}.json", self.repo, self.hub / SNAPSHOTS,
                             self.hub / f"atlas/bundles/{name}.json", policy_path=self.hub / POLICY)

    def block_move_fixture(self, head_block, new_path="block.ts"):
        anchor = "".join(f"retained line {i}\n" for i in range(30))
        original = write(self.repo, "block.ts", "cited start\ncited end\n" + anchor)
        self.base = commit(self.repo, "add cited block before the anchor")
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS,
                          storybook_index=self.path / "stories.json",
                          storybook_fetched_at="2026-11-24T00:00:00Z", storybook_deployment="1")
        if new_path != "block.ts":
            original.rename(self.repo / new_path)
        write(self.repo, new_path, anchor + head_block)
        head = commit(self.repo, "move cited block after the anchor")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        self.spec("block", [locator("cited-block", "block.ts", 1, 2)])
        return head

    def assert_block_relocated(self, head, new_locator):
        impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / "result", BATCH)
        document, = impact["documents"]
        source, = document["sources"]
        self.assertEqual(source["classification"], "moved")
        self.assertEqual(source["new"]["locator"], new_locator)
        self.assertEqual(source["old"]["content_hash"], source["new"]["content_hash"])
        self.assertEqual(impact["decision"], "skip")

    def assert_block_missing(self, head):
        out = self.path / "result"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        document, = impact["documents"]
        source, = document["sources"]
        self.assertEqual(source["classification"], "missing")
        self.assertIsNone(source["new"])
        self.assertEqual(impact["decision"], "hold")
        self.assertEqual({path.name for path in out.iterdir()}, {"impact.json", "summary.md"})

    def test_unique_block_move_relocates_git_range(self):
        head = self.block_move_fixture("cited start\ncited end\n")
        self.assert_block_relocated(head, "block.ts#L31-L32")

    def test_duplicated_block_move_holds_for_missing_git_range(self):
        head = self.block_move_fixture("cited start\ncited end\n" * 2)
        self.assert_block_missing(head)

    def test_edited_block_move_holds_for_missing_git_range(self):
        head = self.block_move_fixture("cited start\nedited end\n")
        self.assert_block_missing(head)

    def test_block_move_inside_renamed_file_relocates_git_range(self):
        head = self.block_move_fixture("cited start\ncited end\n", new_path="renamed.ts")
        self.assert_block_relocated(head, "renamed.ts#L31-L32")

    def test_inspect_requires_explicit_directory_baseline_for_fixtures(self):
        with self.assertRaisesRegex(ValueError, "no Git metadata.*--directory-baseline"):
            inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, self.path / "out", BATCH)

    def test_inspect_regenerates_glossary_from_new_blob_and_projected_docs(self):
        folder = DOCS / "getting-started/glossary"
        old = "## Language\n\n### 플랫폼 구성\n\n**Kernel**:\nOld definition.\n"
        new = old.replace("**Kernel**", "\n**Kernel**").replace("Old definition.", "New definition.")
        new += "\n- **ProjectedMarker** — Appears in the projected sync log.\n"
        new += "\n- **demotionmarker** — Appears in the demotion report.\n"
        new += "\n- **ModelMarker** — Appears only in model output.\n"
        write(self.repo, "GLOSSARY.md", old)
        self.base = commit(self.repo, "add glossary")
        for filename in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / filename).unlink()
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        spec_path = self.hub / "atlas/specs/glossary.json"
        self.spec("glossary", [locator("glossary-md", "GLOSSARY.md")])
        write_json(spec_path, dict(vc.read_json(spec_path), target_doc_id="getting-started/glossary"))
        self.spec("anchor", [locator("anchor", "edited.ts", 2)])
        self.published_bundle("anchor")
        self.published_bundle("glossary")
        for name, content in render_glossary_files(parse_glossary(old), repository=REPOSITORY, revision=self.base).items():
            write(self.hub, folder / name, content.replace("status: draft", "status: reviewed"))
        write(self.hub, DOCS / "demotionmarker.mdx", (
            f"---\ntitle: Reviewed page\nstatus: reviewed\nfeature_bundle: anchor\n"
            f"source_repository: {REPOSITORY}\nsource_revision: {self.base}\n---\n\n"
            f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="edited.ts" lines="L2" />\n'
        ))
        # A published page can outlive a missing approval bundle.
        git(self.hub, "init", "-b", "main")
        (self.hub / "atlas/bundles/glossary.json").unlink()
        commit(self.hub, "publish reviewed glossary without its bundle")

        write(self.repo, "GLOSSARY.md", new)
        write(self.repo, "edited.ts", "prefix\nnext\nstay\nend\n")
        head = commit(self.repo, "ProjectedMarker updates the glossary and evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        write(self.repo, "GLOSSARY.md", old)  # A dirty checkout must not leak into the generation.
        out = self.path / "glossary-sync"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        tree = out / "tree"
        bundle = vc.read_json(tree / "atlas/bundles/glossary.json")
        spec = vc.read_json(tree / "atlas/specs/glossary.json")
        self.assertEqual((spec["revision"], bundle["revision"], bundle["sources"][0]["revision"]), (head, head, head))
        for page in (tree / folder).glob("*.mdx"):
            self.assertIn(f"source_revision: {head}", page.read_text())
            self.assertNotIn(f"/blob/{self.base}/GLOSSARY.md", page.read_text())
        topic = (tree / folder / "platform-architecture.mdx").read_text()
        self.assertIn(f"New definition. |  | [#L6](https://github.com/{REPOSITORY}/blob/{head}/GLOSSARY.md#L6)", topic)
        self.assertNotIn("Old definition.", topic)
        self.assertIn("Appears in the projected sync log.", topic)
        self.assertIn("](/docs/decisions-operations/sync-log/", topic)
        demotion_term = next(line for line in topic.splitlines() if line.startswith("| **demotionmarker** "))
        self.assertIn("](/docs/decisions-operations/sync-log/", demotion_term)
        self.assertIn("status: draft", topic)
        self.assertIn({
            "page": (folder / "platform-architecture.mdx").as_posix(),
            "reason": "invalid prior status record",
            "citations": [],
        }, impact["page_demotions"])
        self.assertIn("Old definition.", (self.hub / folder / "platform-architecture.mdx").read_text())
        shutil.copytree(tree, self.hub, dirs_exist_ok=True)
        log = self.hub / DOCS / f"decisions-operations/sync-log/{BATCH}-features-anchor.mdx"
        log.write_text(log.read_text().replace("\n</details>\n", "\n## 모델 초안\n\nModelMarker\n\n</details>\n"))
        commit(self.hub, "publish glossary projection and sync logs")
        args = ["--repo-dir", str(self.repo), "--hub-root", str(self.hub)]
        self.assertEqual(glossary_main([*args, "--check"]), 0)
        self.assertEqual(glossary_main(args), 0)
        self.assertEqual((self.hub / folder / "platform-architecture.mdx").read_text(), topic)

    def test_inspect_regenerates_glossary_with_whole_file_and_range_sources(self):
        old = "## Language\n\n### 플랫폼 구성\n\n**Kernel**:\nOld definition.\n"
        write(self.repo, "GLOSSARY.md", old)
        self.base = commit(self.repo, "add glossary with a cited term")
        for filename in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / filename).unlink()
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        self.spec("glossary", [
            locator("glossary-kernel", "GLOSSARY.md", 5, 6),
            locator("glossary-md", "GLOSSARY.md"),
        ])
        spec_path = Path("atlas/specs/glossary.json")
        write_json(self.hub / spec_path, dict(vc.read_json(self.hub / spec_path),
                                              target_doc_id="getting-started/glossary"))
        self.published_bundle("glossary")

        new = old.replace("Old definition.", "New definition.")
        write(self.repo, "GLOSSARY.md", new)
        head = commit(self.repo, "update the cited glossary term")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "glossary-sync"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)

        self.assertEqual(impact["decision"], "publish")
        tree = out / "tree"
        pages = tree / DOCS / "getting-started/glossary"
        blob_url = f"https://github.com/{REPOSITORY}/blob/{head}/GLOSSARY.md"
        self.assertIn(f"[`GLOSSARY.md`]({blob_url})", (pages / "index.mdx").read_text())
        topic = (pages / "platform-architecture.mdx").read_text()
        self.assertIn(f"New definition. |  | [#L5]({blob_url}#L5)", topic)
        self.assertEqual(vc.read_json(tree / spec_path)["revision"], head)
        bundle = vc.read_json(tree / "atlas/bundles/glossary.json")
        self.assertEqual(bundle["revision"], head)
        self.assertCountEqual(
            [(source["ref"], source["locator"], source["revision"], source["content_hash"])
             for source in bundle["sources"]],
            [
                ("glossary-md", "GLOSSARY.md", head, "sha256:" + hashlib.sha256(new.encode()).hexdigest()),
                ("glossary-kernel", "GLOSSARY.md#L5-L6", head,
                 "sha256:" + hashlib.sha256(b"**Kernel**:\nNew definition.\n").hexdigest()),
            ],
        )

    def test_publish_preserves_reviewed_glossary_when_unrelated_evidence_changes(self):
        folder = DOCS / "getting-started/glossary"
        glossary = (
            "## Language\n\n### 표준 로그 개발 (log-dev)\n\n"
            "**Validation worker**:\nRuns Validator. Uses a service token.\n\n"
            "**VF review**:\nRecords a review.\n"
        )
        write(self.repo, "GLOSSARY.md", glossary)
        self.base = commit(self.repo, "add glossary")
        for filename in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / filename).unlink()
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        spec_path = self.hub / "atlas/specs/glossary.json"
        self.spec("glossary", [locator("glossary-md", "GLOSSARY.md")])
        write_json(spec_path, dict(vc.read_json(spec_path), target_doc_id="getting-started/glossary"))
        self.spec("anchor", [locator("anchor", "edited.ts", 2)])
        self.published_bundle("glossary")
        self.published_bundle("anchor")

        reviewed = {"index.mdx", "log-dev.mdx"}
        verified_at = "2026-11-24"
        pages = render_glossary_files(parse_glossary(glossary), repository=REPOSITORY, revision=self.base)
        for name, content in pages.items():
            if name in reviewed:
                content = content.replace("status: draft\n", "status: reviewed\n").replace(
                    f"source_revision: {self.base}\n", f"source_revision: {self.base}\nverified_at: {verified_at}\n",
                )
            write(self.hub, folder / name, content)
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "publish reviewed glossary")

        write(self.repo, "edited.ts", "prefix\nnext\nstay\nend\n")
        head = commit(self.repo, "change unrelated cited evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "glossary-sync"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)

        self.assertEqual(impact["decision"], "publish")
        self.assertEqual({doc["doc_id"]: doc["decision"] for doc in impact["documents"]}, {
            "getting-started/glossary": "unaffected", "features/anchor": "review",
        })
        prepared = out / "tree" / folder
        self.assertEqual({path.name for path in prepared.iterdir()}, pages.keys())
        for name in sorted(pages):
            with self.subTest(page=name):
                actual = (prepared / name).read_bytes()
                baseline = subprocess.check_output(["git", "-C", str(self.hub), "show", f"HEAD:{folder / name}"])
                # The batch advances the pin even when the glossary blob is unchanged.
                self.assertEqual(actual, baseline.replace(self.base.encode(), head.encode()))
                if name in reviewed:
                    frontmatter = yaml.safe_load(actual.decode().split("---", 2)[1])
                    self.assertEqual((frontmatter["status"], frontmatter["verified_at"].isoformat()),
                                     ("reviewed", verified_at))

    def database_fixture(self):
        schema = "apps/platform-api/src/db/schema/finding.ts"
        contract = "contracts/finding.md"
        write(self.repo, schema, "const finding = pgSchema('finding');\n"
                                 "export const findings = finding.table('findings', { id: uuid('id').primaryKey() });\n")
        write(self.repo, "apps/platform-api/src/db/schema/core.ts",
              "const core = pgSchema('core');\n"
              "export const actors = core.table('actors', { id: uuid('id').primaryKey() });\n")
        write(self.repo, "apps/platform-api/src/db/schema/survey.ts",
              "const survey = pgSchema('survey');\n"
              "export const responses = survey.table('responses', { id: uuid('id').primaryKey() });\n")
        write(self.repo, "apps/platform-api/src/server.ts", """\
import Fastify from 'fastify';
import { register } from './modules/example/routes.js';
export function buildServer() {
  const app = Fastify();
  app.register(register);
}
""")
        write(self.repo, "apps/platform-api/src/modules/example/routes.ts", """\
import { drizzle } from 'drizzle-orm/node-postgres';
import { findings } from '../../db/schema/finding.js';
import { actors } from '../../db/schema/core.js';
const db = drizzle({});
export function register(app) {
  app.get('/findings', async () => await db.select().from(findings));
  app.get('/actors', async () => await db.select().from(actors));
}
""")
        write(self.repo, contract, "Original contract.\n" * 24)
        rule = "contracts/response-rules.md"
        write(self.repo, rule, "".join(f"Response rule {i}.\n" for i in range(24)))
        self.base = commit(self.repo, "add database sources")
        for filename in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / filename).unlink()
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        self.spec("database", [locator("schema", schema), locator("contract", contract),
                               locator("rule", rule, 3, 5)])
        spec_path = self.hub / "atlas/specs/database.json"
        write_json(spec_path, dict(vc.read_json(spec_path), target_doc_id="server-data/database"))
        prose = self.path / "database-prose.json"
        write_json(prose, {"database": {"text": "overview", "sources": ["contract"]},
                           "schemas": {"finding": ["role", "Finding", ["schema"]]},
                           "finding_tables": {"findings": {"label": "문제 기록", "text": "role", "sources": ["rule"]}},
                           "page_descriptions": {"finding": "문제 기록을 저장하는 테이블", "core": "Core tables",
                                                 "survey": "Survey responses"},
                           "questions": []})
        self.enterContext(patch("automation.collectors.db_schema_docs.PROSE_PATH", prose))
        bundle = export_bundle(spec_path, self.repo, self.hub / SNAPSHOTS,
                               self.hub / "atlas/bundles/database.json", policy_path=self.hub / POLICY,
                               collected_at="2026-11-24T00:00:00Z")
        regenerate_database(self.repo, self.hub / SNAPSHOTS, bundle, self.hub)
        for name in ("index.mdx", "core.mdx", "finding.mdx"):
            path = self.hub / DATABASE_DOCS / name
            self.assertEqual(page_verification(self.hub, name), ("draft", None))
            path.write_text(mark_verified(path.read_text(), "2026-11-24"))
        return schema, contract, rule

    def test_database_migration_only_commit_publishes_fresh_catalog(self):
        self.database_fixture()
        migration = "apps/platform-api/migrations/9999_database_fixture.sql"
        write(self.repo, migration, "ALTER TABLE finding.findings ADD CONSTRAINT id_check CHECK (id IS NOT NULL);\n")
        head = commit(self.repo, "migration only")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "database-sync"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        document, = impact["documents"]
        self.assertEqual({source["classification"] for source in document["sources"]}, {"unchanged"})
        tree = out / "tree"
        catalog = vc.read_json(tree / "atlas/db/catalog.json")
        table = catalog["tables"]["finding.findings"]
        self.assertEqual(table["migrations"], [migration])
        self.assertEqual(table["constraints"][-1]["name"], "id_check")
        self.assertEqual(page_verification(tree, "finding.mdx"), ("draft", None))
        self.assertEqual(page_verification(tree, "core.mdx"), ("verified", "2026-11-24"))
        self.assertIn("Database reference inputs changed (1 paths)", (out / "summary.md").read_text())
        log, = (tree / DOCS / "decisions-operations/sync-log").glob("*.mdx")
        self.assertEqual(log.stem, f"{BATCH}-status-review-{head}")
        self.assertIn("finding.mdx", html.unescape(log.read_text()))
        self.assertFalse((out / "proposals").exists())
        projected = self.path / "migration-projection"
        shutil.copytree(self.hub, projected)
        shutil.copytree(tree, projected, dirs_exist_ok=True)
        self.assertEqual(validate(projected / DOCS, evidence_root=projected), [])

    def test_database_worktree_approval_cannot_upgrade_a_committed_draft(self):
        self.database_fixture()
        finding = self.hub / DATABASE_DOCS / "finding.mdx"
        draft = finding.read_text().replace("status: verified", "status: draft")
        draft = re.sub(r"(?m)^verified_at: .*\n", "", draft)
        finding.write_text(draft)
        git(self.hub, "init", "-b", "main")
        published = commit(self.hub, "publish draft")
        finding.write_text(mark_verified(draft, "2026-11-24"))

        write(self.repo, "apps/platform-api/migrations/9999_fixture.sql", "SELECT 1;\n")
        head = commit(self.repo, "trigger database regeneration")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "database-draft"
        outputs = self.path / "workflow-outputs"
        impact = inspect_from_baseline(self.repo, REPOSITORY, head, self.hub, out, BATCH, github_output=outputs)
        self.assertEqual(impact["decision"], "publish")
        self.assertIn(f"hub_sha={published}", outputs.read_text().splitlines())
        self.assertEqual(page_verification(out / "tree", "finding.mdx"), ("draft", None))
        self.assertEqual(page_verification(out / "tree", "core.mdx"), ("verified", "2026-11-24"))

    def test_database_changed_route_drafts_only_its_page_and_stays_draft_on_replay(self):
        self.database_fixture()
        routes = self.repo / "apps/platform-api/src/modules/example/routes.ts"
        original = routes.read_text()
        routes.write_text(original.replace("from(findings)", "from(findings).limit(1)"))
        head = commit(self.repo, "change finding query")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "route-change"
        self.assertEqual(inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)["decision"], "publish")
        tree = out / "tree"
        summary = (out / "summary.md").read_text()
        self.assertIn("finding.mdx § findings-api", summary)
        self.assertNotIn("core.mdx", summary)
        self.assertEqual(page_verification(tree, "finding.mdx"), ("draft", None))
        self.assertEqual(page_verification(tree, "index.mdx"), ("verified", "2026-11-24"))
        self.assertEqual(page_verification(tree, "core.mdx"), ("verified", "2026-11-24"))

        bundle = vc.read_json(tree / "atlas/bundles/database.json")
        regenerate_database(self.repo, tree / SNAPSHOTS, bundle, tree, check=True)
        shutil.copytree(tree, self.hub, dirs_exist_ok=True)
        routes.write_text("\n" + routes.read_text())
        moved_head = commit(self.repo, "relocate routes")
        git(self.repo, "update-ref", "refs/remotes/origin/main", moved_head)
        replay = self.path / "route-move-replay"
        self.assertEqual(inspect(self.repo, REPOSITORY, moved_head, self.hub, replay, BATCH)["decision"], "publish")
        self.assertNotIn("Database route use changed", (replay / "summary.md").read_text())
        for name in ("index.mdx", "core.mdx", "finding.mdx"):
            self.assertEqual(page_verification(replay / "tree", name), page_verification(tree, name))

    def test_database_pure_line_move_keeps_verified_evidence_and_date(self):
        _, _, rule = self.database_fixture()
        write(self.repo, rule, "\n" + (self.repo / rule).read_text())
        routes = self.repo / "apps/platform-api/src/modules/example/routes.ts"
        routes.write_text("\n" + routes.read_text())
        head = commit(self.repo, "relocate evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "database-line-move"
        self.assertEqual(inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)["decision"], "publish")
        finding = out / "tree" / DATABASE_DOCS / "finding.mdx"
        self.assertIn('lines="L4-L6"', finding.read_text())
        self.assertIn("routes.ts#L7-L7", finding.read_text())
        self.assertEqual(page_verification(out / "tree", "finding.mdx"), ("verified", "2026-11-24"))
        self.assertNotIn("Database route use changed", (out / "summary.md").read_text())

    def test_database_changed_prose_drafts_even_when_evidence_only_moves(self):
        _, _, rule = self.database_fixture()
        prose_path = self.path / "database-prose.json"
        original = vc.read_json(prose_path)
        write(self.repo, rule, "\n" + (self.repo / rule).read_text())
        routes = self.repo / "apps/platform-api/src/modules/example/routes.ts"
        routes.write_text("\n" + routes.read_text())
        head = commit(self.repo, "relocate evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)

        for field in ("body", "description"):
            with self.subTest(field=field):
                prose = original | {
                    "finding_tables": {"findings": original["finding_tables"]["findings"].copy()},
                    "page_descriptions": original["page_descriptions"].copy(),
                }
                if field == "body":
                    prose["finding_tables"]["findings"]["text"] = "Revised table claim"
                else:
                    prose["page_descriptions"]["finding"] = "Revised page description"
                write_json(prose_path, prose)
                out = self.path / f"changed-{field}"
                self.assertEqual(inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)["decision"], "publish")
                self.assertEqual(page_verification(out / "tree", "finding.mdx"), ("draft", None))
                self.assertEqual(page_verification(out / "tree", "core.mdx"), ("verified", "2026-11-24"))
                self.assertIn('lines="L4-L6"', (out / "tree" / DATABASE_DOCS / "finding.mdx").read_text())
                self.assertNotIn("Database route use changed", (out / "summary.md").read_text())

    def test_database_same_pin_requires_a_valid_prior_status_record(self):
        self.database_fixture()
        bundle = vc.read_json(self.hub / "atlas/bundles/database.json")
        survey = self.hub / DATABASE_DOCS / "survey.mdx"
        self.assertEqual(page_verification(self.hub, "survey.mdx"), ("draft", None))
        survey.unlink()
        finding = self.hub / DATABASE_DOCS / "finding.mdx"
        finding.write_text(finding.read_text().replace(bundle["revision"], "0" * 40, 1))
        core = self.hub / DATABASE_DOCS / "core.mdx"
        core.write_text(core.read_text().replace("2026-11-24", "2026-02-30"))
        regenerate_database(self.repo, self.hub / SNAPSHOTS, bundle, self.hub)
        for name in ("survey.mdx", "finding.mdx", "core.mdx"):
            self.assertEqual(page_verification(self.hub, name), ("draft", None))
        self.assertEqual(page_verification(self.hub, "index.mdx"), ("verified", "2026-11-24"))
        regenerate_database(self.repo, self.hub / SNAPSHOTS, bundle, self.hub, check=True)

    def test_database_publish_uses_relocated_whole_file_and_range_locators(self):
        schema, contract, original_rule = self.database_fixture()
        moved = "contracts/renamed.md"
        moved_rule = "contracts/evidence-response.md"
        (self.repo / contract).rename(self.repo / moved)
        (self.repo / original_rule).rename(self.repo / moved_rule)
        rule_path = self.repo / moved_rule
        rule_path.write_text("New first line.\n" + rule_path.read_text())
        # A second changed source turns this batch into a publishable one.
        source = self.repo / schema
        source.write_text(source.read_text().replace("id: uuid", "label: text('label'), id: uuid"))
        head = commit(self.repo, "relocate contract and change schema")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "database-rename-sync"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        document, = impact["documents"]
        self.assertEqual({s["ref"]: s["classification"] for s in document["sources"]},
                         {"schema": "changed", "contract": "moved", "rule": "moved"})
        tree = out / "tree"
        bundle = {r["ref"]: r for r in vc.read_json(tree / "atlas/bundles/database.json")["sources"]}
        self.assertEqual(bundle["contract"]["path"], moved)
        rule = bundle["rule"]
        self.assertEqual((rule["path"], rule["start_line"], rule["end_line"]), (moved_rule, 4, 6))
        overview = (tree / DATABASE_DOCS / "index.mdx").read_text()
        finding = (tree / DATABASE_DOCS / "finding.mdx").read_text()
        self.assertNotIn(f'path="{contract}"', overview + finding)
        self.assertIn(f'rev="{head}" path="{moved}" />', overview)
        self.assertIn(f'rev="{head}" path="{moved_rule}" lines="L4-L6" />', finding)

    def cite_view(self):
        folder = "apps/platform-api/migrations"
        write(self.repo, f"{folder}/0001_create.sql", "CREATE VIEW core.cited AS SELECT 1;\n")
        self.base = commit(self.repo, "create cited view")
        (self.hub / SNAPSHOTS / "storybook-index.json").unlink()
        (self.hub / SNAPSHOTS / "storybook-index.raw.json").unlink()
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        self.spec("view", [dict(ref="view", kind="db_view", schema="core", view="cited")])
        return folder

    def test_later_view_rename_or_schema_move_holds_missing_citation(self):
        folder = self.cite_view()
        for clause in ("RENAME TO renamed", "SET SCHEMA moved"):
            with self.subTest(clause=clause):
                write(self.repo, f"{folder}/0002_change.sql", f"ALTER VIEW core.cited {clause};\n")
                head = commit(self.repo, clause)
                git(self.repo, "update-ref", "refs/remotes/origin/main", head)
                impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / head, BATCH)
                self.assertEqual(impact["decision"], "hold")
                self.assertEqual(impact["documents"][0]["sources"][0]["classification"], "missing")

    def test_unresolved_view_migration_holds_with_location(self):
        folder = self.cite_view()
        path = f"{folder}/0002_dynamic.sql"
        for name in ("other.unrelated", "other.cited", "%I"):
            with self.subTest(name=name):
                write(self.repo, path, f"-- synthetic fixture\nDO $$ BEGIN EXECUTE 'ALTER VIEW {name} RENAME TO moved'; END $$;\n")
                head = commit(self.repo, f"dynamic change for {name}")
                git(self.repo, "update-ref", "refs/remotes/origin/main", head)
                out = self.path / head
                impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
                if name == "other.unrelated":
                    self.assertEqual(impact["decision"], "skip")
                else:
                    self.assertEqual(impact["decision"], "hold")
                    self.assertIn(f"{path}#L2", impact["documents"][0]["sources"][0]["hold_reason"])
                    self.assertIn("Unresolved view change at", (out / "summary.md").read_text())

    def cite_view_with_recorded_unresolved_change(self):
        folder = self.cite_view()
        write(self.repo, f"{folder}/0002_dynamic.sql",
              "DO $$ BEGIN EXECUTE 'ALTER VIEW core.cited RENAME TO moved'; END $$;\n")
        self.base = commit(self.repo, "record the unresolved change in the base snapshot")
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        self.spec("view", [dict(ref="view", kind="db_view", schema="core", view="cited")])
        return folder

    def test_recorded_unresolved_view_change_does_not_hold_later_batch(self):
        self.cite_view_with_recorded_unresolved_change()
        write(self.repo, "unrelated.txt", "unrelated synthetic change\n")
        head = commit(self.repo, "change an unrelated file")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / head, BATCH)
        self.assertEqual(impact["decision"], "skip")

    def test_changed_format_argument_in_recorded_view_change_holds(self):
        folder = self.cite_view()
        path = f"{folder}/0002_dynamic.sql"
        sql = "DO $$ BEGIN EXECUTE format('ALTER VIEW core.%I RENAME TO moved', '{}'); END $$;\n"
        write(self.repo, path, sql.format("unrelated"))
        self.base = commit(self.repo, "record unresolved view change")
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        self.spec("view", [dict(ref="view", kind="db_view", schema="core", view="cited")])
        write(self.repo, path, sql.format("cited"))
        head = commit(self.repo, "change unresolved view argument")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / head, BATCH)
        self.assertEqual(impact["decision"], "hold")
        self.assertEqual(impact["documents"][0]["sources"][0]["hold_reason"],
                         f"Unresolved view change at {path}#L1")

    def test_legacy_unresolved_view_change_matches_pinned_base(self):
        self.cite_view_with_recorded_unresolved_change()
        path = self.hub / SNAPSHOTS / "db-views.json"
        snapshot = vc.read_json(path)
        snapshot["unresolved"][0].pop("content_hash", None)
        write_json(path, snapshot)
        write(self.repo, "unrelated.txt", "unrelated synthetic change\n")
        head = commit(self.repo, "change an unrelated file")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / head, BATCH)
        self.assertEqual(impact["decision"], "skip")

    def test_legacy_unresolved_view_change_holds_without_pinned_base_match(self):
        folder = self.cite_view()
        path = f"{folder}/0002_dynamic.sql"
        snapshot_path = self.hub / SNAPSHOTS / "db-views.json"
        snapshot = vc.read_json(snapshot_path)
        snapshot["unresolved"] = [
            dict(file=path, line=1, kind="dynamic_alter", source=dict(schema="core", view="cited"),
                 target=dict(schema="core", view="moved")),
        ]
        write_json(snapshot_path, snapshot)
        write(self.repo, path, "DO $$ BEGIN EXECUTE 'ALTER VIEW core.cited RENAME TO moved'; END $$;\n")
        head = commit(self.repo, "add DDL missing from the pinned base")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / head, BATCH)
        self.assertEqual(impact["decision"], "hold")
        self.assertEqual(impact["documents"][0]["sources"][0]["hold_reason"],
                         f"Unresolved view change at {path}#L1")

    def pre_send_check_carries_recorded_view_change(self, *, legacy):
        from automation.sync.evidence import Evidence, bundles_in

        self.cite_view_with_recorded_unresolved_change()
        self.spec("view", [dict(ref="view", kind="db_view", schema="core", view="cited"),
                           locator("code", "unchanged.ts", 1)])
        snapshot_path = self.hub / SNAPSHOTS / "db-views.json"
        snapshot = vc.read_json(snapshot_path)
        recorded = snapshot["unresolved"][0]["content_hash"]
        if legacy:
            del snapshot["unresolved"][0]["content_hash"]
            write_json(snapshot_path, snapshot)
        write(self.repo, "unchanged.ts", "changed\n")
        head = commit(self.repo, "change cited code next to the recorded view change")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / head
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        doc = impact["documents"][0]
        bundle = bundles_in(out, impact)[doc["doc_id"]]
        # The draft job has no platform checkout: it reads the hash the inspection verified.
        self.assertEqual(Evidence(out, self.hub, impact).validate_bundle(doc, bundle), "public")
        base = out / "base" / SNAPSHOTS / "db-views.json"
        self.assertEqual(vc.read_json(base)["unresolved"][0]["content_hash"], recorded)
        changed = vc.read_json(base)
        changed["unresolved"][0]["content_hash"] = "sha256:" + "0" * 64
        write_json(base, changed)
        with self.assertRaisesRegex(ValueError, "unresolved view change"):
            Evidence(out, self.hub, impact).validate_bundle(doc, bundle)

    def test_pre_send_check_carries_a_recorded_view_change(self):
        self.pre_send_check_carries_recorded_view_change(legacy=False)

    def test_pre_send_check_carries_a_legacy_view_change_verified_by_inspection(self):
        self.pre_send_check_carries_recorded_view_change(legacy=True)

    def test_new_unresolved_view_change_holds_with_its_own_location(self):
        folder = self.cite_view_with_recorded_unresolved_change()
        path = f"{folder}/0003_dynamic.sql"
        write(self.repo, path, "-- synthetic fixture\nDO $$ BEGIN EXECUTE 'ALTER VIEW core.cited RENAME TO moved'; END $$;\n")
        head = commit(self.repo, "add another unresolved change")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / head
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "hold")
        reason = f"Unresolved view change at {path}#L2"
        source = impact["documents"][0]["sources"][0]
        self.assertEqual(source["classification"], "missing")
        self.assertEqual(source["hold_reason"], reason)
        self.assertIn(reason, html.unescape((out / "summary.md").read_text()))

    def test_publish_repin_sources_pages_catalog_and_summary_deterministically(self):
        self.spec("stable", [locator("moved", "rename.ts", 2, 2), locator("same", "unchanged.ts", 1),
                             dict(ref="story", kind="storybook", story_id="test--default")])
        self.spec("review", [locator("edit", "edited.ts", 2), dict(ref="endpoint", kind="endpoint", endpoint_id="find")])
        self.published_bundle("stable")
        self.published_bundle("review")
        catalog = {"catalog_id": "review", "bundle_id": "review", "repository": REPOSITORY, "revision": self.base,
                   "edges": [], "nodes": [{
                       "id": "node", "kind": "document", "title": "Example", "description": "Fixture",
                       "owner": {"repository": REPOSITORY}, "status": "verified", "evidence_refs": ["edit"],
                       "revision": self.base, "sensitivity": "public", "verified_at": "2026-11-24T00:00:00Z",
                   }]}
        write_json(self.hub / "atlas/catalog/review.json", catalog)
        opening = (f"---\r\ntitle: Test # keep\r\nstatus: verified\r\nsource_repository: {REPOSITORY}\r\n"
                   f"source_revision: '{self.base}' # keep\r\nverified_at: '2026-11-24'\r\n---\r\n")
        moved = f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="rename.ts" lines="L2-L2" />'
        changed = moved.replace("rename.ts", "edited.ts").replace("L2-L2", "L2").replace(" />", ' status="verified" />')
        story = f'<SourceRef kind="storybook" storyId="test--default" rev="{self.base}" />'
        examples = (f"`{moved}`\r\n\r\n~~~mdx\r\n{moved}\r\n~~~\r\n\r\n"
                    f"> ```mdx\r\n> {moved}\r\n\r\n"
                    f"- ```mdx\r\n  {moved}\r\n\r\n")
        stable_text = opening + examples + f"{moved}\r\n{story}\r\n"
        stable_page = self.hub / DOCS / "features/stable/index.mdx"
        stable_page.parent.mkdir(parents=True)
        stable_opening = opening.replace("status: verified", "status: verified\r\nfeature_bundle: stable")
        stable_page.write_bytes(stable_text.replace(opening, stable_opening).encode())
        review_page = self.hub / DOCS / "features/review.mdx"
        review_opening = opening.replace("status: verified", "status: verified\r\nfeature_bundle: review")
        review_page.write_bytes((review_opening + changed + "\r\n").encode())

        result = self.path / "result"
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, result, BATCH)
        self.assertEqual(impact["decision"], "publish")
        self.assertEqual(impact["pr_numbers"], [5])
        self.assertEqual([doc["decision"] for doc in impact["documents"]], ["review", "unaffected"])
        self.assertEqual([src["classification"] for src in impact["documents"][1]["sources"]], ["moved", "unchanged", "unchanged"])
        self.assertEqual(impact["storybook"]["observed_revision"], self.base)
        self.assertFalse(impact["storybook"]["reverified"])
        tree = result / "tree"
        self.assertEqual((tree / stable_page.relative_to(self.hub)).read_bytes().decode(),
                         stable_opening.replace(self.base, self.head)
                         + examples
                         + moved.replace(self.base, self.head).replace("rename.ts", "moved.ts").replace("L2-L2", "L3-L3")
                         + "\r\n" + story.replace(" />", f' batchRev="{self.head}" />') + "\r\n")
        self.assertEqual((tree / review_page.relative_to(self.hub)).read_bytes().decode(),
                         review_opening.replace("status: verified", "status: draft").replace(self.base, self.head)
                         .replace("verified_at: '2026-11-24'\r\n", "") + changed.replace(self.base, self.head)
                         .replace('status="verified"', 'status="unknown"') + "\r\n")
        node = vc.read_json(tree / "atlas/catalog/review.json")["nodes"][0]
        self.assertEqual((node["status"], node["verified_at"]), ("unknown", None))
        self.assertIn(f"{self.base[:7]}..{self.head[:7]}", node["reason"])
        summary = tree / DOCS / f"decisions-operations/sync-log/{BATCH}-features-review.mdx"
        self.assertTrue(summary.exists())
        overview, disclosure, details = summary.read_text().partition("<details>\n")
        self.assertIn("## 동기화 요약", overview)
        self.assertIn(f"{self.base[:7]} → {self.head[:7]}", overview)
        self.assertIn("배치 결정** 발행 검토", overview)
        self.assertIn("features&#47;review** · 검토 필요", overview)
        self.assertIn("features&#47;stable** · 영향 없음", overview)
        self.assertIn("API · 변경 1 / 이동 0 / 그대로 0", overview)
        self.assertIn("기타 · 변경 0 / 이동 1 / 그대로 1", overview)
        self.assertIn("담당자가 할 일", overview)
        self.assertEqual(disclosure, "<details>\n")
        self.assertNotIn("PR &#35;5", overview)
        self.assertIn("PR &#35;5", details)
        self.assertTrue(details.endswith("</details>\n"))
        report = (result / "summary.md").read_text()
        self.assertIn("Story IDs were not re-verified", report)
        self.assertIn("moved: moved", report)
        self.assertIn("edit: changed", report)
        second = self.path / "second"
        inspect(self.repo, REPOSITORY, self.head, self.hub, second, BATCH)
        self.assertEqual({path.relative_to(result): path.read_bytes() for path in result.rglob("*") if path.is_file()},
                         {path.relative_to(second): path.read_bytes() for path in second.rglob("*") if path.is_file()})

    def likec4_fixture(self, path, line):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("diagram", path, line)])
        page = DOCS / "features/review.mdx"
        write(self.hub, page, (
            f"---\ntitle: Diagram\nstatus: draft\nsource_repository: {REPOSITORY}\n"
            f"source_revision: {self.base}\nfeature_bundle: review\n---\n\n"
            '<LikeC4 model="platform" viewId="index" label="Diagram" />\n'
        ))
        url = f"https://github.com/{REPOSITORY}/blob/{self.base}/{path}#L{line}"
        write(self.hub, PLATFORM_MODEL, (
            "specification {\n  element system\n}\n"
            "model {\n  example = system 'Example' {\n"
            "    metadata {\n      evidenceStatus 'verified'\n    }\n"
            f"    link {url}\n"
            "  }\n}\nviews {\n  view index {\n    include *\n  }\n}\n"
        ))
        return page

    def test_likec4_repins_verified_link_to_moved_block(self):
        self.block_move_fixture("cited start\ncited end\n")
        (self.hub / "atlas/specs/block.json").unlink()
        self.likec4_fixture("block.ts", 1)
        self.spec("review", [locator("edit", "edited.ts", 2)])
        write(self.repo, "edited.ts", "prefix\nupdated again\nstay\nend\n")
        head = commit(self.repo, "change independent cited evidence to trigger publish")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        original = (self.hub / PLATFORM_MODEL).read_text()
        out = self.path / "result"
        impact = inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        self.assertEqual((out / "tree" / PLATFORM_MODEL).read_text(), original.replace(
            f"{self.base}/block.ts#L1", f"{head}/block.ts#L31",
        ))

    def test_publish_repins_likec4_citation_with_the_page(self):
        page = self.likec4_fixture("rename.ts", 2)
        (self.repo / "moved.ts").rename(self.repo / "moved file.ts")
        self.head = commit(self.repo, "rename to a path that needs URL encoding")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.head)
        url = f"https://github.com/{REPOSITORY}/blob/{self.base}/rename.ts?plain=1#L2"
        changed = f"https://github.com/{REPOSITORY}/blob/{self.base}/edited.ts#L2"
        external = "https://github.com/Other/Repo/blob/main/README.md"
        declarations = (
            "  inline = system { metadata { evidenceStatus 'verified' } link " + url + "\n  }\n"
            "  wrapped = system { metadata { evidenceStatus 'verified' }\n"
            "    link\n      " + url + "\n  }\n"
            "  analytics = system { metadata { evidenceStatus 'unknown' }\n"
            f"    link {changed}\n    link {url}\n    link {external}\n  }}\n"
        )
        model = write(self.hub, PLATFORM_MODEL, (
            "specification { element system }\nmodel {\n" + declarations
            + "}\nviews { view index { include * } }\n"
        )).read_text()
        out = self.path / "result"
        inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        _, files, removals = artifact_files(out)
        self.assertFalse(removals)
        projected = self.path / "projected"
        shutil.copytree(self.hub, projected)
        for path, content in files.items():
            target = projected / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        self.assertIn(f"source_revision: {self.head}", (projected / page).read_text())
        self.assertEqual(validate(projected / DOCS, evidence_root=projected), [])
        self.assertEqual(files[PLATFORM_MODEL].decode(), model.replace(
            f"{self.base}/rename.ts?plain=1#L2", f"{self.head}/moved%20file.ts?plain=1#L3", 3,
        ))
        impact = vc.read_json(out / "impact.json")
        self.assertIn({"page": page.as_posix(), "citations": [f"LikeC4 platform/index · analytics · {changed}"]},
                      impact["unresolved_diagram_evidence"])

    def test_likec4_compares_the_published_view_and_advances_unknown_node_evidence(self):
        page = self.likec4_fixture("rename.ts", 2)
        self.published_bundle("review")
        model = self.hub / PLATFORM_MODEL
        diagram = model.read_text().replace("evidenceStatus 'verified'", "evidenceStatus 'unknown'")
        model.write_text(diagram.replace("  }\n}\nviews", "  }\n  target = system\n  example -> target 'Reads'\n}\nviews"))
        mdx = self.hub / page
        citation = f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="rename.ts" lines="L2" />'
        mdx.write_text(mdx.read_text().replace("status: draft", "status: reviewed") + "\n" + citation + "\n")
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve the view and its citation")

        clean = self.path / "clean-diagram"
        stable = inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, clean, BATCH)
        self.assertNotIn("page_demotions", stable)
        new_url = f"https://github.com/{REPOSITORY}/blob/{self.head}/moved.ts#L3"
        self.assertIn(new_url, (clean / "tree" / PLATFORM_MODEL).read_text())
        content = (clean / "tree" / page).read_text()
        self.assertIn("status: reviewed", content)
        self.assertIn(f'rev="{self.head}" path="moved.ts" lines="L3"', content)

        model.write_text(model.read_text().replace("'Example'", "'Changed node title'"))
        dirty = self.path / "dirty-diagram"
        changed = inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, dirty, BATCH)
        self.assertIn("status: draft", (dirty / "tree" / page).read_text())
        self.assertIn({"page": page.as_posix(), "reason": "cited evidence changed",
                       "citations": ["LikeC4 platform/index"]}, changed["page_demotions"])

    def test_inspect_leaves_other_repository_link_on_verified_node(self):
        self.likec4_fixture("rename.ts", 2)
        path = self.hub / PLATFORM_MODEL
        external = "https://github.com/Other/Repo/blob/main/README.md"
        model = path.read_text().replace(
            "/rename.ts#L2\n", f"/rename.ts#L2\n    link {external}\n",
        )
        path.write_text(model)
        out = self.path / "result"
        inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        _, files, _ = artifact_files(out)
        self.assertEqual(files[PLATFORM_MODEL].decode(), model.replace(
            f"{self.base}/rename.ts#L2", f"{self.head}/moved.ts#L3",
        ))

    def test_source_bound_page_uses_default_sample_likec4_model(self):
        page = self.likec4_fixture("rename.ts", 2)
        (self.hub / PLATFORM_MODEL).unlink()
        sample = Path("atlas/models/sample/sample.c4")
        write(self.hub, sample, (ROOT / sample).read_text())
        mdx = self.hub / page
        mdx.write_text(mdx.read_text().replace(' model="platform"', "").replace("status: draft", "status: reviewed"))
        self.published_bundle("review")
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve the sample view")
        self.assertEqual(validate(self.hub / DOCS, evidence_root=self.hub), [])

        out = self.path / "sample-view"
        impact = inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        projected = (out / "tree" / page).read_text()
        self.assertIn("status: reviewed", projected)
        self.assertIn(f"source_revision: {self.head}", projected)
        self.assertNotIn("page_demotions", impact)

    def test_unresolved_optional_likec4_link_does_not_repeat_a_demotion(self):
        write(self.repo, "optional.ts", "original evidence\n")
        self.database_fixture()
        page = self.likec4_fixture("optional.ts", 1)
        self.spec("review", [locator("stable", "unchanged.ts", 1)])
        self.published_bundle("review")
        model = self.hub / PLATFORM_MODEL
        model.write_text(model.read_text().replace("evidenceStatus 'verified'", "evidenceStatus 'unknown'"))
        mdx = self.hub / page
        mdx.write_text(mdx.read_text().replace("status: draft", "status: reviewed"))
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve the page with a resolvable optional link")
        url = f"https://github.com/{REPOSITORY}/blob/{self.base}/optional.ts#L1"
        citation = f"LikeC4 platform/index · example · {url}"
        migration = "apps/platform-api/migrations"
        log = DOCS / "decisions-operations/sync-log"

        write(self.repo, "optional.ts", "changed evidence\n")
        write(self.repo, f"{migration}/9998_first.sql", "-- first migration\n")
        head = commit(self.repo, "change the optional evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "first-pin"
        first = inspect_from_baseline(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        tree = out / "tree"
        self.assertIn("status: draft", (tree / page).read_text())
        self.assertIn({"page": page.as_posix(), "reason": "citation could not be resolved", "citations": [citation]},
                      first["page_demotions"])
        self.assertTrue((tree / log / f"{BATCH}-status-review-{head}.mdx").is_file())
        shutil.copytree(tree, self.hub, dirs_exist_ok=True)
        commit(self.hub, "publish the first pin")

        write(self.repo, f"{migration}/9999_second.sql", "-- second migration\n")
        head = commit(self.repo, "advance the migration pin")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "second-pin"
        second = inspect_from_baseline(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        self.assertEqual(second["decision"], "publish")
        self.assertIn("status: draft", (out / "tree" / page).read_text())
        self.assertNotIn("page_demotions", second)
        self.assertEqual(second["unresolved_diagram_evidence"], [{"page": page.as_posix(), "citations": [citation]}])
        self.assertIn(escape_text(citation), (out / "summary.md").read_text())
        self.assertFalse((out / "tree" / log).exists())

    def test_inspect_refuses_required_link_outside_managed_model_file(self):
        self.likec4_fixture("rename.ts", 2)
        path = self.hub / PLATFORM_MODEL
        url = f"https://github.com/{REPOSITORY}/blob/{self.base}/rename.ts#L2"
        path.write_text(path.read_text().replace(f"    link {url}\n", ""))
        write(self.hub, PLATFORM_MODEL.with_name("extra.c4"), f"model {{ extend example {{ link {url}\n }} }}\n")

        out = self.path / "result"
        with self.assertRaisesRegex(ValueError, r"could not re-pin verified node example: .*moved\.ts#L3"):
            inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertFalse(out.exists())

    def test_changed_verified_likec4_evidence_repins_and_demotes_owners_and_page(self):
        page = self.likec4_fixture("edited.ts", 2)
        edited = self.repo / "edited.ts"
        edited.write_text("insert at start\n" + edited.read_text())
        self.head = commit(self.repo, "shift the changed evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.head)
        # The diagram drives the review independently of the page's unchanged bundle.
        self.spec("review", [locator("stable", "unchanged.ts", 1)])
        self.spec("changed", [locator("edit", "edited.ts", 2)])
        self.published_bundle("review")
        mdx = self.hub / page
        mdx.write_text(mdx.read_text().replace("status: draft", "status: reviewed")
                       + '\n<LikeC4 model="platform" viewId="second" label="Second view" />\n')
        old = f"https://github.com/{REPOSITORY}/blob/{self.base}/edited.ts#L2"
        new = f"https://github.com/{REPOSITORY}/blob/{self.head}/edited.ts#L3"
        stable = f"https://github.com/{REPOSITORY}/blob/{self.base}/unchanged.ts#L1"
        path = self.hub / PLATFORM_MODEL
        original = path.read_text().replace(
            "  }\n}\nviews",
            "  }\n"
            f'  shared = system {{ metadata {{ evidenceStatus "verified" owner "team" }} link {old}\n  }}\n'
            f"  padded = system {{ metadata {{ evidenceStatus ' verified ' }} link {old}\n  }}\n"
            f'  markdown = system {{ metadata {{ evidenceStatus """verified""" }} link {old}\n  }}\n'
            f"  array = system {{ metadata {{ evidenceStatus ['verified'] }} link {old}\n  }}\n"
            f"  extended = system {{ link {old}\n  }}\n"
            "  extend extended { metadata { evidenceStatus 'verified' } }\n"
            f"  stable = system {{ metadata {{ evidenceStatus 'verified' }} link {stable}\n  }}\n"
            "}\nviews",
        ).replace("    include *\n  }\n}", "    include *\n  }\n  view second { include * }\n}")
        path.write_text(original)
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve the diagram and its embedding page")

        out = self.path / "result"
        impact = inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        self.assertEqual(impact["diagram_demotions"], [
            {"element": element, "views": ["index", "second"], "citations": [{"old": old, "new": new}]}
            for element in ("array", "example", "extended", "markdown", "padded", "shared")
        ])
        tree = out / "tree"
        self.assertEqual((tree / PLATFORM_MODEL).read_text(), original.replace(old, new)
                         .replace("evidenceStatus 'verified'", "evidenceStatus 'unknown'", 1)
                         .replace('evidenceStatus "verified"', 'evidenceStatus "unknown"')
                         .replace("evidenceStatus ' verified '", "evidenceStatus ' unknown '")
                         .replace('evidenceStatus """verified"""', 'evidenceStatus """unknown"""')
                         .replace("evidenceStatus ['verified']", "evidenceStatus ['unknown']")
                         .replace("extend extended { metadata { evidenceStatus 'verified' } }",
                                  "extend extended { metadata { evidenceStatus 'unknown' } }")
                         .replace(stable, stable.replace(self.base, self.head)))
        self.assertIn("status: draft", (tree / page).read_text())
        self.assertEqual([item["reason"] for item in impact["page_demotions"]], ["cited evidence changed"])
        self.assertEqual(impact["page_demotions"][0]["page"], page.as_posix())
        self.assertNotIn("unresolved_diagram_evidence", impact)
        summary = (out / "summary.md").read_text()
        self.assertIn("## LikeC4 elements requiring review", summary)
        self.assertIn("example", summary)
        projected = self.path / "projected"
        shutil.copytree(self.hub, projected, ignore=shutil.ignore_patterns(".git"))
        shutil.copytree(tree, projected, dirs_exist_ok=True)
        self.assertEqual(validate(projected / DOCS, evidence_root=projected), [])

    def test_publish_refuses_missing_likec4_evidence(self):
        out = self.path / "result"
        self.likec4_fixture("edited.ts", 4)
        self.spec("review", [locator("edit", "edited.ts", 2)])
        with self.assertRaisesRegex(ValueError, r"LikeC4.*edited\.ts#L4.*citation is missing"):
            inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertFalse(out.exists())

    def test_missing_overrides_review_and_writes_only_reports(self):
        self.spec("missing", [locator("gone", "edited.ts", 4)])
        self.spec("changed", [locator("edit", "edited.ts", 2)])
        self.published_bundle("missing")
        page = DOCS / "features/missing.mdx"
        write(self.hub, page, (
            f"---\ntitle: Missing\nstatus: verified\nfeature_bundle: missing\nsource_repository: {REPOSITORY}\n"
            f"source_revision: {self.base}\nverified_at: '2026-11-24'\n---\n"
            f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="edited.ts" lines="L4" />\n'
        ))
        out = self.path / "result"
        report = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertEqual(report["decision"], "hold")
        self.assertEqual({file.name for file in out.iterdir()}, {"impact.json", "summary.md"})
        summary = (out / "summary.md").read_text()
        self.assertIn("A maintainer must re-pin this document by hand", summary)
        self.assertIn("gone: missing", summary)
        self.assertEqual(report["page_demotions"], [{
            "page": page.as_posix(), "reason": "citation could not be resolved (batch held)", "citations": ["edited.ts#L4"],
        }])

    def test_deleted_snapshot_entry_is_missing(self):
        write_json(self.repo / self.endpoint, [])
        head = commit(self.repo, "remove endpoint")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        self.spec("missing", [dict(ref="endpoint", kind="endpoint", endpoint_id="find")])
        report = inspect(self.repo, REPOSITORY, head, self.hub, self.path / "result", BATCH)
        self.assertEqual(report["documents"][0]["sources"][0]["classification"], "missing")

    def test_skip_and_non_main_head_guard(self):
        self.spec("same", [locator("same", "unchanged.ts")])
        out = self.path / "result"
        self.assertEqual(inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)["decision"], "skip")
        self.assertEqual({file.name for file in out.iterdir()}, {"impact.json", "summary.md"})
        summary = (out / "summary.md").read_text()
        self.assertIn("unchanged: 1", summary)
        self.assertNotIn("unchanged.ts", summary)
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.base)
        with self.assertRaisesRegex(ValueError, "origin/main"):
            inspect(self.repo, REPOSITORY, self.head, self.hub, self.path / "refused", BATCH)

    def test_edited_citation_cannot_relocate_to_an_unrelated_copy(self):
        self.spec("review", [locator("edit", "edited.ts", 2)])
        write(self.repo, "edited.ts", "prefix\nnew version\nstay\nend\nextra\nedit me\n")
        head = commit(self.repo, "add unrelated copy of former citation")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        impact = inspect(self.repo, REPOSITORY, head, self.hub, self.path / "result", BATCH)
        document = impact["documents"][0]
        source = document["sources"][0]
        self.assertEqual((source["classification"], document["decision"], impact["decision"]),
                         ("changed", "review", "publish"))
        self.assertEqual(source["new"]["start_line"], 2)

    def test_badges_follow_changed_evidence_in_the_same_claim(self):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("stable", "unchanged.ts", 1)])
        self.published_bundle("review")
        badge = "<EvidenceStatus status = 'verified' />"
        changed = f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="edited.ts" lines="L2" />'
        unchanged = changed.replace("edited.ts", "unchanged.ts").replace("L2", "L1")
        intro = (f"---\ntitle: Test\nstatus: draft\nfeature_bundle: review\n"
                 f"source_repository: {REPOSITORY}\nsource_revision: {self.base}\n---\n")
        layouts = {
            "features/finding/index.mdx": (
                f"| Status | Source |\n| --- | --- |\n| {badge} | {changed} |\n| {badge} | {unchanged} |\n"
            ),
            "system-atlas/platform.mdx": (
                f"- <TraceLayer layer=\"backend\" /> {badge} Claim\n  continued {changed}\n"
                f"- {badge} {unchanged}\n"
            ),
            "paragraph.mdx": (
                f"Claim {badge} with example `{badge}`\ncontinued {changed}\n\n"
                f"Other claim {badge} {unchanged}\n"
            ),
        }
        for path, body in layouts.items():
            write(self.hub, DOCS / path, intro + body)
        out = self.path / "result"
        inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        for path, body in layouts.items():
            with self.subTest(path=path):
                expected = body.replace(badge, badge.replace("verified", "unknown"), 1).replace(
                    changed, changed.replace(" />", ' status="unknown" />')
                ).replace(self.base, self.head)
                self.assertTrue((out / "tree" / DOCS / path).read_text().endswith(expected))

    def test_merged_log_keeps_its_pin_when_the_next_batch_drops_its_source(self):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("stable", "unchanged.ts", 1)])
        first = self.path / "first"
        inspect(self.repo, REPOSITORY, self.head, self.hub, first, BATCH)
        shutil.copytree(first / "tree", self.hub, dirs_exist_ok=True)
        log = DOCS / f"decisions-operations/sync-log/{BATCH}-features-review.mdx"
        original = (self.hub / log).read_bytes()
        self.assertIn(self.head.encode(), original)
        self.assertIn(b'lines="L2"', original)

        spec = self.hub / "atlas/specs/review.json"
        data = vc.read_json(spec)
        data["locators"] = [source for source in data["locators"] if source["ref"] != "edit"]
        write_json(spec, data)
        write(self.repo, "unchanged.ts", "another value\n")
        write(self.repo, "edited.ts", "one new line\n" + (self.repo / "edited.ts").read_text())
        head = commit(self.repo, "next batch")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        second = self.path / "second"
        self.assertEqual(inspect(self.repo, REPOSITORY, head, self.hub, second, "2026-11-26")["decision"], "publish")
        self.assertFalse((second / "tree" / log).exists())
        same_day = self.path / "same-day"
        self.assertEqual(inspect(self.repo, REPOSITORY, head, self.hub, same_day, BATCH)["decision"], "publish")
        self.assertFalse((same_day / "tree" / log).exists())
        same_day_logs = list((same_day / "tree" / log.parent).glob("*.mdx"))
        self.assertEqual(len(same_day_logs), 1)
        self.assertIn(head, same_day_logs[0].read_text())
        shutil.copytree(second / "tree", self.hub, dirs_exist_ok=True)
        self.assertEqual((self.hub / log).read_bytes(), original)
        self.assertEqual(validate(self.hub / DOCS, evidence_root=self.hub), [])

    def test_historical_sources_still_require_valid_formats_and_allowlist(self):
        opening = f"---\ntitle: Log\nstatus: draft\nsource_revision: {self.base}\n---\n"
        path = DOCS / "decisions-operations/sync-log/old.mdx"
        template = '<SourceRef kind="git" repo="{}" rev="{}" path="{}" lines="{}" />'
        for args, error in [
            ((REPOSITORY, self.base, "edited.ts", "L4-L1"), "line range"),
            ((REPOSITORY, self.base, "../edited.ts", "L2"), "path"),
            ((REPOSITORY, "short", "edited.ts", "L2"), "revision"),
            (("other/repo", self.base, "edited.ts", "L2"), "allowlisted"),
        ]:
            with self.subTest(error=error):
                write(self.hub, path, opening + template.format(*args))
                self.assertIn(error, "\n".join(validate(self.hub / DOCS, evidence_root=self.hub)))

    def test_verification_dates_require_prior_catalog_verification_and_head_evidence(self):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("stable", "unchanged.ts", 1),
                             dict(ref="story", kind="storybook", story_id="test--default")])
        self.published_bundle("review")
        unknown = dict(id="unknown", kind="document", title="Example", description="Fixture",
                       owner={"repository": REPOSITORY}, status="unknown", evidence_refs=["stable"],
                       revision=self.base, sensitivity="public", verified_at=None, reason="Not checked")
        verified = dict(unknown, id="verified", status="verified", verified_at="2026-11-24T00:00:00Z")
        write_json(self.hub / "atlas/catalog/review.json",
                   dict(catalog_id="review", bundle_id="review", repository=REPOSITORY, revision=self.base,
                        edges=[], nodes=[unknown, verified]))
        opening = (f"---\ntitle: Example\nstatus: verified\nsource_repository: {REPOSITORY}\n"
                   f"source_revision: {self.base}\nverified_at: '2026-11-24'\nfeature_bundle: review\n---\n")
        refs = {
            "no-source": "",
            "story-only": f'<SourceRef kind="storybook" storyId="test--default" rev="{self.base}" />',
            "checked": f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="unchanged.ts" lines="L1" />',
        }
        for name, ref in refs.items():
            write(self.hub, DOCS / f"{name}.mdx", opening + ref + "\n")
        out = self.path / "result"
        inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        tree = out / "tree"
        nodes = vc.read_json(tree / "atlas/catalog/review.json")["nodes"]
        with self.subTest(item="catalog"):
            self.assertEqual([node["verified_at"] for node in nodes], [None, "2026-11-24T00:00:00Z"])
        for name, expected in (("no-source", "2026-11-24"), ("story-only", "2026-11-24"), ("checked", "2026-11-24")):
            with self.subTest(name=name):
                self.assertIn(f"verified_at: '{expected}'", (tree / DOCS / f"{name}.mdx").read_text())

    def test_shared_bundle_preserves_only_published_claims_with_unchanged_evidence(self):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("move", "rename.ts", 2)])
        self.published_bundle("review")
        git(self.hub, "init", "-b", "main")
        page_dir = DOCS / "features/review"
        intro = (
            f"---\ntitle: Test\nstatus: verified\nfeature_bundle: review\n"
            f"source_repository: {REPOSITORY}\nsource_revision: {self.base}\nverified_at: '2026-11-24'\n---\n\n"
        )
        badge = '<EvidenceStatus status="verified" />'
        for name in ("moved", "changed", "edited-prose", "missing-date"):
            citation = "edited.ts" if name == "changed" else "rename.ts"
            source = f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="{citation}" lines="L2" />'
            text = intro + f"<details>\n<summary>Claim</summary>\n\n😀 Original {badge}\n\n{source}\n\n</details>\n"
            if name == "missing-date":
                text = text.replace("verified_at: '2026-11-24'\n", "")
            write(self.hub, page_dir / f"{name}.mdx", text)
        commit(self.hub, "publish baseline review")
        edited_path = self.hub / page_dir / "edited-prose.mdx"
        edited_path.write_text(edited_path.read_text().replace("Original", "Revised"))

        out = self.path / "mixed"
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        projected = out / "tree" / page_dir
        stable = (projected / "moved.mdx").read_text()
        self.assertIn("verified_at: '2026-11-24'", stable)
        self.assertIn(badge, stable)
        self.assertIn('path="moved.ts" lines="L3"', stable)
        for name in ("changed", "edited-prose", "missing-date"):
            text = (projected / f"{name}.mdx").read_text()
            self.assertIn("status: draft", text)
            self.assertNotIn("verified_at:", text)
        for name in ("changed", "edited-prose"):
            self.assertIn('<EvidenceStatus status="unknown" />', (projected / f"{name}.mdx").read_text())
        reported = {(Path(row["page"]).stem, row["reason"]): row["citations"] for row in impact["page_demotions"]}
        self.assertEqual(reported["changed", "cited evidence changed"], ["edited.ts#L2"])
        self.assertIn(("edited-prose", "published claim text changed"), reported)
        self.assertIn(("missing-date", "invalid prior status record"), reported)

        shutil.copytree(out / "tree", self.hub, dirs_exist_ok=True)
        commit(self.hub, "publish mixed statuses")
        write(self.repo, "edited.ts", "prefix\nthird version\nstay\nend\n")
        head = commit(self.repo, "change the already drafted claim again")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        replay = self.path / "mixed-again"
        later = inspect(self.repo, REPOSITORY, head, self.hub, replay, BATCH)
        self.assertNotIn("page_demotions", later)
        for page in projected.glob("*.mdx"):
            base_fields = yaml.safe_load(page.read_text().split("---", 2)[1])
            head_fields = yaml.safe_load((replay / "tree" / page_dir / page.name).read_text().split("---", 2)[1])
            for key in ("status", "verified_at"):
                self.assertEqual(base_fields.get(key), head_fields.get(key))

    def test_verified_badges_compare_resolved_reference_links_in_document_context(self):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("stable", "unchanged.ts", 1)])
        self.published_bundle("review")
        relative = DOCS / "features/review.mdx"
        source = f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="unchanged.ts" lines="L1" />'
        badge = '<EvidenceStatus status="verified" />'
        page = write(self.hub, relative, (
            f"---\ntitle: Claims\nstatus: reviewed\nfeature_bundle: review\n"
            f"source_repository: {REPOSITORY}\nsource_revision: {self.base}\n---\n\n"
            f"## Resolved destination\n\n- Claim [policy][policy] {badge} {source}\n\n"
            f"## Unchanged claim\n\n- Repeated claim {badge} {source}\n\n"
            f"## Original context\n\n- Repeated claim {badge} {source}\n\n"
            "[policy]: https://example.com/old-policy\n"
        ))
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve the claims")
        self.assertEqual(validate(self.hub / DOCS, evidence_root=self.hub), [])
        original = page.read_text()
        page.write_text(original.replace("/old-policy", "/new-policy"))
        self.assertEqual(validate(self.hub / DOCS, evidence_root=self.hub), [])
        out = self.path / "new-definition"
        inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        text = (out / "tree" / relative).read_text()
        self.assertIn("status: draft", text)
        self.assertIn('Claim [policy][policy] <EvidenceStatus status="unknown" />', text)
        self.assertEqual(text.count(badge), 2)

        page.write_text(original.replace("## Original context", "## Different context"))
        out = self.path / "new-context"
        inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        text = (out / "tree" / relative).read_text()
        self.assertIn('## Different context\n\n- Repeated claim <EvidenceStatus status="unknown" />', text)
        self.assertEqual(text.count(badge), 2)

        page.write_text(original.replace("## Resolved destination", "Independent introduction.\n\n## Resolved destination"))
        out = self.path / "new-introduction"
        inspect_from_baseline(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        text = (out / "tree" / relative).read_text()
        self.assertIn("status: draft", text)
        self.assertEqual(text.count(badge), 3)

    def test_visible_menus_badge_compares_claim_outside_disclosure(self):
        relative = DOCS / "platform-foundation/permissions/blocked-screen.mdx"
        # Frozen copy of the verified page: the live page changes with each docs sync.
        original = (ROOT / "tests/fixtures/docs/sync/blocked-screen-visible-menus.mdx").read_text()
        row = next(line for line in original.splitlines() if line.startswith("|") and "`visibleMenus`" in line)
        refs = re.findall(r'rev="([0-9a-f]{40})" path="([^"]+)" lines="L(\d+)-L(\d+)"', row)
        locators = [locator(f"source-{index}", path, int(first), int(last))
                    for index, (_, path, first, last) in enumerate(refs)]
        for _, path, _, last in refs:
            write(self.repo, path, "fixture evidence\n" * int(last))
        self.base = commit(self.repo, "record the visibleMenus citation fixtures")
        for filename in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / filename).unlink()
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS)
        self.spec("permissions", [*locators, locator("trigger", "edited.ts", 2)])
        self.published_bundle("permissions")
        opening = original.split("---", 2)[1].replace(refs[0][0], self.base)
        row = row.replace(refs[0][0], self.base)

        def disclosure(text):
            return re.search(r"<details>.*?</details>", text)[0]

        page = write(self.hub, relative, f"---{opening}---\n\n| 화면에서 하는 일 | 구현 예시 |\n| --- | --- |\n{row}\n")
        item = write(self.hub, relative.with_name("menu-list.mdx"),
                     f"---{opening}---\n\n- Menu visibility\n\n  The sidebar hides inaccessible menus. {disclosure(row)}\n")
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve the visibleMenus disclosures")
        self.assertEqual(validate(self.hub / DOCS, evidence_root=self.hub), [])

        for path, before, after in (
            (page, "화면이 열 수 없는 메뉴를 숨깁니다.", "화면이 모든 메뉴를 숨깁니다."),
            (item, "hides inaccessible menus", "hides all menus"),
        ):
            original = path.read_text()
            changed = original.replace(before, after)
            self.assertNotEqual(changed, original)
            self.assertEqual(disclosure(changed), disclosure(original))
            path.write_text(changed)
        self.assertEqual(validate(self.hub / DOCS, evidence_root=self.hub), [])
        write(self.repo, "edited.ts", "prefix\ntrigger a publish\nstay\nend\n")
        head = commit(self.repo, "trigger a pin change with independent evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "changed-row"
        impact = inspect_from_baseline(self.repo, REPOSITORY, head, self.hub, out, BATCH)
        for path in (page, item):
            relative = path.relative_to(self.hub)
            with self.subTest(page=relative):
                projected = (out / "tree" / relative).read_text()
                self.assertIn('<EvidenceStatus status="unknown" />', disclosure(projected))
                self.assertIn({"page": relative.as_posix(), "reason": "published claim text changed", "citations": []},
                              impact["page_demotions"])

    def test_only_page_rendering_changed_props_consumes_the_prop_snapshot(self):
        source = "Card.tsx"
        code = ("export interface CardProps {\n  tone: 'blue';\n  label: string;\n}\n"
                "export function Card(props: CardProps) {}\n")
        write(self.repo, source, code)
        self.base = commit(self.repo, "add component")
        for name in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / name).unlink()
        extraction = self.hub / "atlas/specs/components.json"
        write_json(extraction, dict(repository=REPOSITORY, revision=self.base, components=[
            dict(name="Card", package="@example/ui", source_path=source, props_type="CardProps"),
        ]))
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS, components_spec=extraction)
        snapshot_path = self.hub / SNAPSHOTS / "component-props.json"
        snapshot = vc.read_json(snapshot_path)
        snapshot["snapshot"]["locator"] = extraction.relative_to(self.hub).as_posix()
        write_json(snapshot_path, snapshot)
        self.spec("review", [
            locator("export", source, 5),
            dict(ref="tone", kind="component_prop", component="Card", prop="tone"),
            dict(ref="label", kind="component_prop", component="Card", prop="label"),
        ])
        spec = self.hub / "atlas/specs/review.json"
        write_json(spec, dict(vc.read_json(spec), bundle_id="review-v1"))
        self.published_bundle("review")
        write_json(self.hub / "atlas/catalog/review.json", dict(
            catalog_id="review", bundle_id="review-v1", repository=REPOSITORY, revision=self.base, edges=[],
            nodes=[dict(id=ref, kind="document", title=ref, description="fixture", owner={"repository": REPOSITORY},
                        status="verified", evidence_refs=[ref], revision=self.base, sensitivity="public",
                        verified_at="2026-11-24T00:00:00Z") for ref in ("tone", "label")],
        ))
        intro = (
            f"---\ntitle: Card\nstatus: verified\nfeature_bundle: review\n"
            f"source_repository: {REPOSITORY}\nsource_revision: {self.base}\nverified_at: '2026-11-24'\n---\n\n"
        )
        pages = DOCS / "features/review"
        write(self.hub, pages / "with-props.mdx", intro + '<PropsTable component="Card" />\n')
        write(self.hub, pages / "export-only.mdx", intro +
              f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="{source}" lines="L5" />\n')
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "approve component evidence")
        snapshot_path.write_text("Dirty worktree snapshot")
        write(self.repo, source, "// shifted\n" + code.replace("'blue'", "'red'"))
        self.head = commit(self.repo, "move export and change one prop")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.head)
        out = self.path / "props"
        result = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        projected = out / "tree" / pages
        self.assertIn("status: draft", (projected / "with-props.mdx").read_text())
        self.assertIn("status: verified", (projected / "export-only.mdx").read_text())
        self.assertIn('lines="L6"', (projected / "export-only.mdx").read_text())
        tone, label = vc.read_json(out / "tree/atlas/catalog/review.json")["nodes"]
        self.assertEqual((tone["status"], tone["verified_at"]), ("unknown", None))
        self.assertEqual((label["status"], label["verified_at"]), ("verified", "2026-11-24T00:00:00Z"))
        self.assertIn({
            "page": (pages / "with-props.mdx").as_posix(), "reason": "cited evidence changed", "citations": ["Card.tone"],
        }, result["page_demotions"])
        catalog, = [row for row in result["page_demotions"] if row.get("claim_id")]
        self.assertEqual((catalog["page"], catalog["claim_id"]), ("atlas/catalog/review.json", "tone"))
        self.assertEqual(catalog["citations"], ["tone: Card.tsx#L2 → Card.tsx#L3"])
        self.assertIn("§ tone", html.unescape((out / "summary.md").read_text()))
        log, = (out / "tree" / DOCS / "decisions-operations/sync-log").glob("*.mdx")
        self.assertIn("§ tone", html.unescape(log.read_text()))

    def new_prop_fixture(self, *, card="", badge="", collision=False, remove=False):
        for name in ("storybook-index.json", "storybook-index.raw.json"):
            (self.hub / SNAPSHOTS / name).unlink()
        for name, prop in (("Card", "tone"), ("Badge", "color")):
            write(self.repo, f"{name}.tsx", f"export interface {name}Props {{\n  {prop}: string;\n}}\n"
                       f"export function {name}(props: {name}Props) {{}}\n")
        self.base = commit(self.repo, "component baseline")
        extraction = self.hub / "atlas/specs/components.json"
        write_json(extraction, dict(repository=REPOSITORY, revision=self.base, components=[
            dict(name=name, package="@example/ui", source_path=f"{name}.tsx", props_type=f"{name}Props")
            for name in ("Card", "Badge")
        ]))
        collect_snapshots(self.repo, REPOSITORY, self.base, self.hub / SNAPSHOTS, components_spec=extraction)
        snapshot_path = self.hub / SNAPSHOTS / "component-props.json"
        snapshot = vc.read_json(snapshot_path)
        snapshot["snapshot"]["locator"] = extraction.relative_to(self.hub).as_posix()
        write_json(snapshot_path, snapshot)
        self.spec("card", [dict(ref="tone", kind="component_prop", component="Card", prop="tone"),
                           locator("export", "Card.tsx", 4),
                           locator("prop-card-label" if collision else "trigger", "edited.ts", 2)])
        self.published_bundle("card")
        page = DOCS / "features/card.mdx"
        write(self.hub, page,
              f"---\ntitle: Card\nstatus: verified\nfeature_bundle: card\n"
              f"source_repository: {REPOSITORY}\nsource_revision: {self.base}\nverified_at: '2026-11-24'\n---\n\n"
              '<PropsTable component="Card" />\n')
        write(self.repo, "Card.tsx", "export interface CardProps {\n" +
              ("" if remove else "  tone: string;\n") + card + "}\nexport function Card(props: CardProps) {}\n")
        write(self.repo, "Badge.tsx", "export interface BadgeProps {\n  color: string;\n" + badge + "}\nexport function Badge(props: BadgeProps) {}\n")
        write(self.repo, "edited.ts", "prefix\ntrigger a publish\nstay\nend\n")
        self.head = commit(self.repo, "add or remove component evidence")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.head)
        return page

    def test_head_props_are_bound_auditable_and_demote_rendering_page(self):
        page = self.new_prop_fixture(card="  size?: number;\n  label?: string;\n",
                                     badge="  hidden?: boolean;\n")
        # A prop-only change must trigger publication on its own.
        write(self.repo, "edited.ts", "prefix\nnew version\nstay\nend\n")
        self.head = commit(self.repo, "isolate the prop-only change")
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.head)
        out = self.path / "added"
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "publish")
        tree = out / "tree"
        policy(tree)
        self.assertEqual(validate(tree / DOCS, evidence_root=tree), [])
        document, = vc.read_json(out / "impact.json")["documents"]
        added = document["added_sources"]
        self.assertEqual([(source["ref"], source["component"], source["prop"]) for source in added],
                         [("prop-card-label", "Card", "label"), ("prop-card-size", "Card", "size")])
        bundle = bundles_in(out, impact)["features/card"]
        for new, source in zip(added, bundle["sources"][-2:], strict=True):
            self.assertEqual(source, dict(new, repository=REPOSITORY, revision=self.head, classification="public"))
        self.assertNotEqual(input_hash(impact), input_hash(dict(impact, documents=[
            {key: value for key, value in document.items() if key != "added_sources"}
        ])))
        evidence = Evidence(out, self.hub, impact)
        self.assertEqual(evidence.validate_bundle(document, bundle), "public")
        payload = evidence.payload(document, bundle)
        self.assertEqual(payload["untrusted_changed_sources"], [])
        self.assertEqual([source["ref"] for source in payload["untrusted_added_sources"]],
                         ["prop-card-label", "prop-card-size"])
        self.assertIn("status: draft", (tree / page).read_text())
        self.assertIn({"page": page.as_posix(), "reason": "cited evidence changed",
                       "citations": ["Card.label", "Card.size"]}, impact["page_demotions"])
        log, = (tree / DOCS / "decisions-operations/sync-log").glob("*.mdx")
        for path in (out / "summary.md", log):
            report = html.unescape(path.read_text())
            self.assertIn("추가된 근거", report)
            self.assertIn("prop-card-label", report)

    def test_removed_prop_still_holds(self):
        self.new_prop_fixture(remove=True, card="  label?: string;\n")
        out = self.path / "removed"
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], "hold")
        self.assertEqual(impact["documents"][0]["sources"][0]["classification"], "missing")
        self.assertFalse((out / "tree").exists())

    def test_generated_prop_ref_collision_errors(self):
        self.new_prop_fixture(card="  label?: string;\n", collision=True)
        with self.assertRaisesRegex(ValueError, "prop-card-label"):
            inspect(self.repo, REPOSITORY, self.head, self.hub, self.path / "collision", BATCH)

    def test_identifier_prop_names_get_schema_safe_refs(self):
        long_name = "a" * 191
        self.new_prop_fixture(card="  _internal?: boolean;\n  $active?: boolean;\n  aria_Label2?: string;\n"
                                   f"  $?: boolean;\n  __?: boolean;\n  이름?: string;\n  {long_name}?: string;\n")
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, self.path / "identifiers", BATCH)
        doc, = impact["documents"]
        refs = {source["prop"]: source["ref"] for source in doc["added_sources"]}
        self.assertEqual({key: refs[key] for key in ("_internal", "$active", "aria_Label2")}, {
            "_internal": "prop-card-internal", "$active": "prop-card-active", "aria_Label2": "prop-card-aria-label2",
        })
        fallback = {key: refs[key] for key in ("$", "__", "이름", long_name)}
        for prop, ref in fallback.items():
            digest = hashlib.sha256(f"Card.{prop}".encode()).hexdigest()[:16]
            self.assertEqual(ref, f"prop-card-x{digest}")
        self.assertEqual(len(set(refs.values())), len(refs))
        validate_impact(impact)
        bundle = vc.read_json(self.path / "identifiers/tree/atlas/bundles/card.json")
        self.assertIn("prop-card-active", {source["ref"] for source in bundle["sources"]})

    def test_no_new_cited_prop_preserves_legacy_input_hash(self):
        self.new_prop_fixture(badge="  hidden?: boolean;\n")
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, self.path / "unchanged-props", BATCH)
        doc, = impact["documents"]
        self.assertNotIn("added_sources", doc)
        self.assertEqual(list(doc), ["doc_id", "decision", "sources"])
        legacy = vc.canonical_json_hash(dict(base=self.base, head=self.head, sources=sorted(
            (doc["doc_id"], source["ref"], source["new"]["content_hash"]) for source in doc["sources"]
        )))
        self.assertEqual(impact["input_hash"], legacy)
        validate_impact(impact)

    def pregate_fixture(self, *, remove_prop=False, decision="publish"):
        page = self.new_prop_fixture(remove=remove_prop, card="  label?: string;\n")
        out = self.path / "gate"
        impact = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertEqual(impact["decision"], decision)
        obsolete = SNAPSHOTS / "obsolete.json"
        if decision == "publish":
            write_json(self.hub / obsolete, {})
            impact["remove_paths"] = [obsolete.as_posix()]
            write_json(out / "impact.json", impact)
        contracts = write(self.hub, "scripts/validate_contracts.py",
                          "from pathlib import Path\n"
                          f"assert not Path({obsolete.as_posix()!r}).exists(), 'obsolete snapshot survived'\n"
                          "print('contracts gate ran')\n")
        docs = write(self.hub, "scripts/validate_docs.py",
                     "import sys\nfrom pathlib import Path\n"
                     f"sys.path.insert(0, {str(ROOT)!r})\n"
                     f"sys.path.insert(0, {str(ROOT / 'scripts')!r})\n"
                     "from scripts.validate_docs import validate\n"
                     f"issues = validate(Path({str(DOCS)!r}), evidence_root=Path.cwd())\n"
                     "if issues:\n    print(*issues, sep='\\n')\n    sys.exit(1)\n"
                     "print('docs gate ran')\n")
        git(self.hub, "init", "-b", "main")
        commit(self.hub, "prepare clean gate checkout")
        return out, page, contracts, docs

    def run_pregate(self, out, root=None, env=None):
        return subprocess.run(
            [sys.executable, "-m", "automation.sync.pregate", "--run-dir", str(out),
             "--hub-root", str(self.hub if root is None else root)],
            cwd=ROOT, capture_output=True, text=True, env={**os.environ, **(env or {})},
        )

    def test_pregate_accepts_clean_checkout_and_applies_removals(self):
        out, page, _, _ = self.pregate_fixture()
        result = self.run_pregate(out)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("contracts gate ran", result.stdout)
        self.assertIn("docs gate ran", result.stdout)
        # The gates ran on a disposable projection; the Hub checkout is untouched.
        self.assertIn("status: verified", (self.hub / page).read_text())
        self.assertEqual(git(self.hub, "status", "--porcelain", "--untracked-files=all", "--ignored"), "")

    def test_pregate_removes_only_exact_tracked_paths_like_publication(self):
        out, _, _, _ = self.pregate_fixture()
        impact = vc.read_json(out / "impact.json")
        # The publisher's literal `ls-files` misses a case alias, so the snapshot survives publication.
        impact["remove_paths"] = [(SNAPSHOTS / "OBSOLETE.json").as_posix()]
        write_json(out / "impact.json", impact)
        result = self.run_pregate(out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("obsolete snapshot survived", result.stderr)

    def test_pregate_rejects_unbound_props_table_row(self):
        out, _, _, _ = self.pregate_fixture()
        bundle_path = out / "tree/atlas/bundles/card.json"
        bundle = vc.read_json(bundle_path)
        bundle["sources"] = [source for source in bundle["sources"] if source["ref"] != "prop-card-label"]
        write_json(bundle_path, bundle)
        result = self.run_pregate(out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prop is missing from the feature bundle: Card.label", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_pregate_skips_hold_without_running_validators(self):
        out, page, contracts, docs = self.pregate_fixture(remove_prop=True, decision="hold")
        before = (self.hub / page).read_bytes()
        for script in (contracts, docs):
            script.write_text("raise SystemExit('validator should not run')\n")
        result = self.run_pregate(out)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertEqual((self.hub / page).read_bytes(), before)

    def test_pregate_keeps_ignored_files_and_refuses_ignored_targets(self):
        out, page, _, _ = self.pregate_fixture()
        local = SNAPSHOTS / "local.json"
        write(self.hub, ".gitignore", f"{local.as_posix()}\n/{page.as_posix()}\n")
        commit(self.hub, "ignore a local snapshot")
        write_json(self.hub / local, {"local": True})
        impact = vc.read_json(out / "impact.json")
        impact["remove_paths"].append(local.as_posix())
        write_json(out / "impact.json", impact)
        result = self.run_pregate(out, env={"GIT_LITERAL_PATHSPECS": "1"})
        self.assertTrue((self.hub / local).exists(), "pregate deleted an untracked ignored file")
        # The page is tracked, so an ignore rule on it does not stop `git add`; the gate still runs.
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        git(self.hub, "reset", "--hard", "-q")
        obsolete = self.hub / SNAPSHOTS / "obsolete.json"
        self.assertTrue(obsolete.exists())
        cases = {
            # An untracked ignored file at the target keeps its bytes.
            "present": ("present.json", "present.json"),
            # A case-insensitive volume resolves the target to an ignored file of another case.
            "case": ("folded.json", "FOLDED.json"),
            # An absent target that Git would ignore is refused before anything changes.
            "absent": ("absent.json", None),
        }
        ignorecase = subprocess.run(["git", "-C", str(self.hub), "config", "--bool", "core.ignorecase"],
                                    capture_output=True, text=True).stdout.strip()
        if ignorecase == "true":
            # U+212A KELVIN SIGN folds onto `k` on a case-insensitive volume, but not in Git's ignore matching.
            cases["unicode"] = ("\u212aelvin.json", "kelvin.json")
        else:
            del cases["case"]  # A case-sensitive volume keeps both names as separate files.
        for label, (target, existing) in cases.items():
            with self.subTest(label):
                rule = SNAPSHOTS / (existing or target)
                write(self.hub, ".gitignore", f"{local.as_posix()}\n{rule.as_posix()}\n")
                commit(self.hub, f"ignore {label}")
                if existing:
                    write(self.hub, SNAPSHOTS / existing, "local ignored bytes")
                write_json(out / "tree" / SNAPSHOTS / target, {"proposed": True})
                result = self.run_pregate(out, env={"GIT_LITERAL_PATHSPECS": "1"})
                if label == "unicode":
                    # Git's ignore rules miss the alias, so the gates run, but only on the projection.
                    self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f"proposed path is ignored by Git: {(SNAPSHOTS / target).as_posix()}",
                                  result.stderr)
                if existing:
                    self.assertEqual((self.hub / SNAPSHOTS / existing).read_text(), "local ignored bytes")
                    (self.hub / SNAPSHOTS / existing).unlink()
                self.assertTrue(obsolete.exists(), "a refused run removed a tracked path")
                self.assertEqual(git(self.hub, "status", "--porcelain", "--untracked-files=all"), "")
                (out / "tree" / SNAPSHOTS / target).unlink()

    def test_pregate_refuses_dirty_or_nested_checkout(self):
        out, page, _, _ = self.pregate_fixture()
        original = (self.hub / page).read_bytes()
        nested = self.hub / "atlas"
        result = self.run_pregate(out, nested)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checkout root", result.stderr)
        write(self.hub, "untracked.txt", "unsaved work")
        result = self.run_pregate(out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("clean git checkout", result.stderr)
        self.assertEqual((self.hub / page).read_bytes(), original)

    def test_workflow_gates_uploaded_tree_before_reserve(self):
        jobs = yaml.safe_load((ROOT / ".github/workflows/docs-sync.yml").read_text())["jobs"]
        steps = jobs["inspect"]["steps"]
        analyze, = (i for i, step in enumerate(steps) if step.get("id") == "inspect")
        upload, = (i for i, step in enumerate(steps) if step.get("with", {}).get("name") == "docs-sync")
        gate, = (i for i, step in enumerate(steps) if "automation.sync.pregate" in step.get("run", ""))
        self.assertLess(analyze, upload)
        self.assertLess(upload, gate)
        self.assertEqual(steps[gate]["if"], "steps.inspect.outputs.decision == 'publish'")
        # The loader must not leave bytecode in the checkout the gate promises not to change.
        self.assertEqual(steps[gate]["env"].get("PYTHONDONTWRITEBYTECODE"), "1")
        self.assertIn("inspect", jobs["reserve"]["needs"])

    def test_carried_storybook_tags_keep_observed_verification_and_validate(self):
        self.spec("review", [locator("edit", "edited.ts", 2), locator("stable", "unchanged.ts", 1),
                             dict(ref="story", kind="storybook", story_id="test--default")])
        self.published_bundle("review")
        page = DOCS / "storybook.mdx"
        opening = (f"---\ntitle: Example\nstatus: verified\nsource_repository: {REPOSITORY}\n"
                   f"source_revision: {self.base}\nverified_at: '2026-11-24'\nfeature_bundle: review\n---\n")
        story = f'<SourceRef kind="storybook" storyId="test--default" rev="{self.base}" status="verified" />'
        code = f'<SourceRef kind="git" repo="{REPOSITORY}" rev="{self.base}" path="unchanged.ts" lines="L1" />'
        write(self.hub, page, opening + story + "\n\n" + code + "\n")
        list_page = DOCS / "storybook-list.mdx"
        write(self.hub, list_page, opening + '<StoryList title="Test" />\n\n' + code + "\n")
        out = self.path / "result"
        inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        tree = out / "tree"
        repinned = (tree / page).read_text()
        self.assertIn(f'rev="{self.base}" status="verified" batchRev="{self.head}"', repinned)
        self.assertIn("verified_at: '2026-11-24'", repinned)
        self.assertIn("verified_at: '2026-11-24'", (tree / list_page).read_text())
        policy(tree)
        self.assertEqual(validate(tree / DOCS, evidence_root=tree), [])
        shutil.copytree(tree, self.hub, dirs_exist_ok=True)
        write(self.repo, "edited.ts", "prefix\nthird version\nstay\nend\n")
        next_head = commit(self.repo, "change code after the Storybook carry-forward")
        git(self.repo, "update-ref", "refs/remotes/origin/main", next_head)
        next_out = self.path / "next"
        inspect(self.repo, REPOSITORY, next_head, self.hub, next_out, "2026-11-26")
        self.assertIn(f'rev="{self.base}" status="verified" batchRev="{next_head}"',
                      (next_out / "tree" / page).read_text())
        forged = repinned.replace(f' batchRev="{self.head}"', "")
        write(tree, page, forged.replace(f'rev="{self.base}"', f'rev="{self.head}"'))
        self.assertIn("observed revision", "\n".join(validate(tree / DOCS, evidence_root=tree)))

    def test_carried_storybook_catalog_item_keeps_observed_verification(self):
        self.spec("review", [locator("edit", "edited.ts", 2),
                             dict(ref="story", kind="storybook", story_id="test--default")])
        self.published_bundle("review")
        node = dict(id="story", kind="story", title="Example", description="Fixture",
                    owner={"repository": REPOSITORY}, status="verified", evidence_refs=["story"],
                    revision=self.base, sensitivity="public", verified_at="2026-11-24T00:00:00Z")
        write_json(self.hub / "atlas/catalog/review.json",
                   dict(catalog_id="review", bundle_id="review", repository=REPOSITORY, revision=self.base,
                        edges=[], nodes=[node]))
        out = self.path / "result"
        inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        tree = out / "tree"
        self.assertEqual(vc.read_json(tree / "atlas/catalog/review.json")["nodes"], [node])
        bundle_path = tree / "atlas/bundles/review.json"
        bundle = vc.read_json(bundle_path)
        self.assertEqual(bundle["sources"][1]["observed_revision"], self.base)
        bundle["sources"][1]["observed_revision"] = self.head
        write_json(bundle_path, bundle)
        issues = vc.validate_contracts(bundle_path, snapshots=tree / SNAPSHOTS).issues
        self.assertTrue(any("observed revision" in issue for issue in issues), issues)

    def test_non_utf8_git_path_is_reported_and_does_not_block_publish(self):
        self.spec("review", [locator("edit", "edited.ts", 2)])
        blob = git(self.repo, "rev-parse", "HEAD:edited.ts")
        subprocess.run(["git", "-C", str(self.repo), "update-index", "-z", "--index-info"],
                       input=f"100644 {blob}\t".encode() + b"uncitable-\xff.ts\0", check=True)
        git(self.repo, "-c", "user.name=Sync Fixture", "-c", "user.email=fixture@example.invalid",
            "commit", "-m", "add an uncitable path")
        head = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "update-ref", "refs/remotes/origin/main", head)
        out = self.path / "result"
        self.assertEqual(inspect(self.repo, REPOSITORY, head, self.hub, out, BATCH)["decision"], "publish")
        impact = vc.read_json(out / "impact.json")
        record = {"status": "A", "old_path": None, "new_path": None,
                  "uncitable_new_path": r"b'uncitable-\xff.ts'"}
        self.assertIn(record, impact["changed_paths"])
        self.assertIn(record, impact["commits"][0]["paths"])
        self.assertIn("1 uncitable non-UTF-8 path", (out / "summary.md").read_text())
        shutil.copytree(out / "tree", self.hub, dirs_exist_ok=True)
        next_out = self.path / "later"
        later = inspect(self.repo, REPOSITORY, head, self.hub, next_out, "2026-11-26")
        self.assertEqual(later["decision"], "skip")
        self.assertEqual(later["uncitable_paths"], [record["uncitable_new_path"]])
        self.assertEqual(later["changed_paths"], [])
        self.assertIn("1 uncitable non-UTF-8 path", (next_out / "summary.md").read_text())

    def test_git_ref_uses_its_exact_locator_when_a_snapshot_ref_overlaps(self):
        old = dict(kind="git", repository=REPOSITORY, revision=self.base, path="edited.ts", start_line=2)
        old_route = dict(old, kind="route", locator="edited.ts#L2")
        git_source = dict(kind="git", old=old, new=dict(old, revision=self.head, start_line=3), classification="moved")
        snapshot = dict(kind="route", old=old_route, new=dict(old_route, revision=self.head, locator="edited.ts#L4"),
                        classification="changed")
        for sources in ([git_source, snapshot], [snapshot, git_source]):
            with self.subTest(sources=sources):
                [(locator_fields, authority)] = index_refs([{"sources": sources}]).values()
                self.assertEqual((locator_fields["lines"], authority), ("L3", "git"))


class RenderTests(unittest.TestCase):
    def test_bidi_controls_are_removed_from_rendered_text(self):
        self.assertEqual(one_line("fix \u202eevidence\u202c"), "fix evidence")
        self.assertEqual(one_line("👩\u200d💻"), "👩\u200d💻")

    def setUp(self):
        self.sha = "a" * 40
        hostile = "<script> {process.env.X}\nimport x from 'y'\nexport const frontmatter = {}\n[a](javascript:..)\n" \
                  "![a](https://example.invalid) https://example.invalid www.example.invalid test@example.invalid ``` </SourceRef> ---"
        self.proposal = {
            "doc_id": "features/test", "bundle_id": "test", "title": "---\nstatus: verified\n😀",
            "status": "draft", "source_revision": self.sha, "review_required": True,
            "sections": [{"heading": hostile, "claims": [{"text": hostile, "source_refs": ["example", "route", "story"]}]}],
            "unknowns": [hostile],
        }
        defaults = dict(repository=REPOSITORY, revision=self.sha, classification="public", content_hash="sha256:" + "a" * 64)
        self.bundle = dict(bundle_id="test", target_doc_id="features/test", repository=REPOSITORY, revision=self.sha,
                           collected_at="2026-11-25T00:00:00Z", sources=[
                               dict(defaults, ref="example", kind="git", path='src/a<"&>.tsx', start_line=1, end_line=2, locator="loc"),
                               dict(defaults, ref="route", kind="route", method="GET", path="/example", locator="src/a`b.ts#L6-L7"),
                               dict(defaults, ref="story", kind="storybook", story_id="test--default", locator="https://example.invalid/index.json"),
                           ])

    def test_hostile_content_parses_as_text_and_passes_node_gate(self):
        docs = ROOT / "apps/docs"
        if not (docs / "node_modules").is_dir():
            self.skipTest("apps/docs/node_modules is absent; MDX gate is unavailable")
        rendered = render_proposal(self.proposal, self.bundle)
        self.assertEqual(rendered, render_proposal(self.proposal, self.bundle))
        with tempfile.TemporaryDirectory() as temp:
            content = Path(temp).resolve() / "content"
            write(content, "test.mdx", rendered)
            script = """
                import { checkContent } from './scripts/check-mdx.mjs';
                import { createProcessor } from '@mdx-js/mdx';
                import { applyMdxPreset } from 'fumadocs-mdx/config';
                import { readFileSync } from 'node:fs';
                import { join } from 'node:path';
                const dir = process.argv[1];
                const issues = checkContent(dir);
                if (issues.length) throw Error(issues.join('\\n'));
                const parser = createProcessor({ ...await applyMdxPreset()('bundler'), format: 'mdx' });
                const source = readFileSync(join(dir, 'test.mdx'), 'utf8').split(/^---$/m)[2];
                const names = [];
                function inspect(node) {
                  if (['link', 'image', 'html', 'code'].includes(node.type)) throw Error(node.type);
                  if (node.type.startsWith('mdx')) {
                    if (!node.name) throw Error(node.type);
                    names.push(node.name);
                  }
                  (node.children ?? []).forEach(inspect);
                }
                inspect(parser.parse(source));
                if (names.join(',') !== 'SourceRef,SourceRef,SourceRef,EvidenceStatus') throw Error(names);
            """
            result = subprocess.run(["node", "--input-type=module", "-e", script, str(content)],
                                    cwd=docs, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rendered_storybook_reference_has_observation_and_batch_revisions(self):
        self.bundle["sources"][2]["observed_revision"] = observed = "b" * 40
        rendered = render_proposal(self.proposal, self.bundle)
        self.assertIn(f'<SourceRef kind="storybook" storyId="test--default" rev="{observed}" batchRev="{self.sha}" />',
                      rendered)

    def test_model_verdict_never_verifies(self):
        verdict = dict(doc_id="features/test", bundle_id="test", source_revision=self.sha,
                       proposal_hash=vc.proposal_hash(self.proposal), section_index=0, claim_index=0,
                       reviewer=dict(kind="model", id="fixture"), verdict="verified", source_refs=["example", "story", "route"])
        self.assertIn('<EvidenceStatus status="inferred" />', render_proposal(self.proposal, self.bundle, [verdict]))
        verdict["reviewer"]["kind"] = "human"
        self.assertIn('<EvidenceStatus status="verified" />', render_proposal(self.proposal, self.bundle, [verdict]))
        verdict["verdict"] = "blocked"
        self.assertIn('<EvidenceStatus status="blocked" />', render_proposal(self.proposal, self.bundle, [verdict]))


class FakeGitHubRunner(Runner):
    def __init__(self, root, gh, *, fail_gate=False):
        super().__init__(root)
        self.gh_executable = str(gh)
        self.fail_gate = fail_gate

    def gh(self, *args, check=True):
        return self._call(sys.executable, self.gh_executable, *args, check=check)

    def gates(self):
        if self.fail_gate:
            raise subprocess.CalledProcessError(1, "gate")
        return ["fixture gate"]


def install_fake_github(self):
    self.state = self.path / "gh-state.json"
    self.summary = self.path / "step-summary"
    self.gh = write(self.path, "gh", """#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
file = Path(os.environ["FAKE_GH_STATE"])
state = json.loads(file.read_text())
if sys.argv[1] == "api":
    prefix = "repos/example/hub/git/ref/heads/"
    assert sys.argv[2].startswith(prefix) and sys.argv[3:] == ["--jq", ".object.sha"]
    branch = sys.argv[2].removeprefix(prefix)
    sys.exit(subprocess.run(
        ["git", "--git-dir", os.environ["FAKE_GH_REMOTE"], "rev-parse", "--verify", "refs/heads/" + branch],
    ).returncode)
verb = sys.argv[2]
state["calls"].append(sys.argv[1:])
if verb == "list":
    prs = [dict(pr, headRefOid=subprocess.run(
        ["git", "--git-dir", os.environ["FAKE_GH_REMOTE"], "rev-parse", "--verify", "refs/heads/" + pr["headRefName"]],
        capture_output=True, text=True).stdout.strip()) for pr in state["prs"]]
    print(json.dumps(prs))
elif verb == "create":
    if state.get("transient_failure"):
        print("Temporary API error", file=sys.stderr)
        file.write_text(json.dumps(state))
        sys.exit(1)
    if state.get("refuse"):
        print("GraphQL: GitHub Actions is not permitted to create or approve pull requests", file=sys.stderr)
        file.write_text(json.dumps(state))
        sys.exit(1)
    pr = {"number": 20, "url": "https://example.invalid/20", "headRefName": sys.argv[sys.argv.index("--head")+1],
          "baseRefName": "main", "isCrossRepository": False, "author": {"login": "app/github-actions"},
          "body": sys.argv[sys.argv.index("--body")+1]}
    state["prs"].append(pr)
    print(pr["url"])
elif verb == "close":
    state["prs"] = [pr for pr in state["prs"] if pr["number"] != int(sys.argv[3])]
elif verb == "edit":
    next(pr for pr in state["prs"] if pr["number"] == int(sys.argv[3]))["body"] = sys.argv[sys.argv.index("--body")+1]
file.write_text(json.dumps(state))
""")
    self.gh.chmod(0o755)
    write_json(self.state, {"calls": [], "prs": []})
    env = patch.dict(os.environ, {"FAKE_GH_STATE": str(self.state), "FAKE_GH_REMOTE": str(self.remote),
                                  "GITHUB_STEP_SUMMARY": str(self.summary),
                                  "GITHUB_REPOSITORY": "example/hub", "HUB_DEFAULT_BRANCH": "main"})
    env.start()
    self.addCleanup(env.stop)


class PublishTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.platform = self.path / "platform"
        self.platform.mkdir()
        git(self.platform, "init", "-b", "main")
        self.revisions = {}
        for letter in "abc":
            write(self.platform, "synthetic.txt", letter)
            self.revisions[letter] = commit(self.platform, f"synthetic platform {letter}")
        git(self.platform, "update-ref", "refs/remotes/origin/main", self.revisions["c"])
        self.remote = self.path / "remote.git"
        self.remote.mkdir()
        git(self.remote, "init", "--bare", "-b", "main")
        seed = self.seed = self.path / "seed"
        seed.mkdir()
        git(seed, "init", "-b", "main")
        policy(seed)
        write(seed, DOCS / "test.mdx", "---\ntitle: Base\nstatus: draft\n---\n")
        commit(seed, "base")
        git(seed, "push", str(self.remote), "main")
        self.run = self.path / "run"
        install_fake_github(self)
        self.make_artifact("b")

    def make_artifact(self, letter, *, decision="publish", base="a"):
        old = dict(ref="source", kind="git", revision=self.revisions[base], repository=REPOSITORY,
                   content_hash="sha256:" + "a" * 64, locator="src/a.ts#L2", path="src/a.ts", start_line=2)
        head = self.revisions[letter]
        new = dict(old, revision=head, content_hash=old["content_hash"] if decision == "skip" else "sha256:" + letter * 64)
        state, doc_decision = {"publish": ("changed", "review"), "skip": ("unchanged", "unaffected"),
                               "hold": ("missing", "hold")}[decision]
        impact = dict(batch_date=BATCH, repository=REPOSITORY, base=old["revision"], head=head, commits=[],
                      changed_paths=[], pr_numbers=[], decision=decision, remove_paths=[],
                      storybook=dict(carried_forward=False, observed_revision=None, reverified=False),
                      documents=[dict(doc_id="features/test", decision=doc_decision, sources=[
                          dict(ref="source", kind="git", classification=state, old=old, new=None if decision == "hold" else new),
                      ])])
        impact["input_hash"] = input_hash(impact)
        write_json(self.run / "impact.json", impact)
        if decision == "publish":
            write(self.run / "tree", DOCS / "test.mdx", f"---\ntitle: Update {letter}\nstatus: draft\n---\n")
            self.write_platform_snapshot(self.run / "tree", letter)
        elif (self.run / "tree").exists():
            shutil.rmtree(self.run / "tree")

    def write_platform_snapshot(self, root, letter):
        write_json(root / SNAPSHOTS / "git-tree.json",
                   {"snapshot": {"kind": "git_tree", "repository": REPOSITORY, "revision": self.revisions[letter]}})

    def clone(self, name="checkout", *, detached=True):
        path = self.path / name
        git(self.path, "clone", str(self.remote), str(path))
        if detached:
            git(path, "switch", "--detach")
        return path

    def run_publish(self, path, **kwargs):
        inspected_hub = os.environ.get("HUB_INSPECT_SHA", git(path, "rev-parse", "HEAD"))
        with patch.dict(os.environ, {"HUB_INSPECT_SHA": inspected_hub}), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            publish(self.run, path, platform=self.platform,
                    runner=FakeGitHubRunner(path, self.gh, fail_gate=kwargs.pop("fail_gate", False)), **kwargs)
        return output.getvalue()

    def remote_tip(self):
        return git(self.remote, "rev-parse", f"refs/heads/docs-sync/{BATCH}")

    def assert_nonpublish_closes_superseded_pr(self, decision):
        self.run_publish(self.clone())
        tip = self.remote_tip()
        self.make_artifact("c", decision=decision)
        self.run_publish(self.clone("reconcile"))
        state = vc.read_json(self.state)
        self.assertEqual(state["prs"], [])
        comment = state["calls"][-1][-1]
        for value in (decision, self.revisions["b"], self.revisions["c"], "source" if decision == "hold" else "unchanged"):
            self.assertIn(value, comment)
        self.assertEqual(self.remote_tip(), tip)

    def test_publish_then_skip_closes_superseded_pr(self):
        self.assert_nonpublish_closes_superseded_pr("skip")

    def test_publish_then_hold_closes_superseded_pr(self):
        self.assert_nonpublish_closes_superseded_pr("hold")

    def advance_default_to_b(self, *, match_proposal=False):
        self.write_platform_snapshot(self.seed, "b")
        if match_proposal:
            write(self.seed, DOCS / "test.mdx", "---\ntitle: Update b\nstatus: draft\n---\n")
        hub_sha = commit(self.seed, "separately re-pin the default branch to B")
        git(self.seed, "push", str(self.remote), "main")
        return hub_sha

    def assert_same_revision_closes_proposal(self, decision):
        self.run_publish(self.clone())
        tip = self.remote_tip()
        hub_sha = self.advance_default_to_b(match_proposal=decision == "publish")
        self.make_artifact("b", decision=decision, base="b")
        with patch.dict(os.environ, {"HUB_INSPECT_SHA": hub_sha}):
            self.run_publish(self.clone("reconcile"))
        state = vc.read_json(self.state)
        self.assertEqual(state["prs"], [])
        self.assertEqual(state["calls"][-1][:3], ["pr", "close", "20"])
        comment = state["calls"][-1][-1]
        for value in (decision, self.revisions["b"], {
            "skip": "Cited evidence is unchanged",
            "hold": "features/test/source: cited evidence is missing",
            "publish": "The projected tree matches the Hub default branch.",
        }[decision]):
            self.assertIn(value, comment)
        self.assertEqual(self.remote_tip(), tip)

    def test_same_revision_skip_closes_open_proposal(self):
        self.assert_same_revision_closes_proposal("skip")

    def test_same_revision_hold_closes_open_proposal(self):
        self.assert_same_revision_closes_proposal("hold")

    def test_same_revision_matching_default_tree_closes_open_proposal(self):
        self.assert_same_revision_closes_proposal("publish")

    def test_default_advance_after_checkout_blocks_closure(self):
        self.run_publish(self.clone())
        tip = self.remote_tip()
        inspected = self.clone("inspected")
        hub_sha = git(inspected, "rev-parse", "HEAD")
        self.advance_default_to_b()
        self.make_artifact("c", decision="skip")
        prior = vc.read_json(self.state)["prs"]
        with patch.dict(os.environ, {"HUB_INSPECT_SHA": hub_sha}):
            with self.assertRaisesRegex(ValueError, "Hub default branch advanced after inspection"):
                self.run_publish(inspected)
        self.assertEqual(vc.read_json(self.state)["prs"], prior)
        self.assertEqual(self.remote_tip(), tip)

    def test_missing_inspected_hub_sha_blocks_closure(self):
        self.run_publish(self.clone())
        prior = vc.read_json(self.state)["prs"]
        tip = self.remote_tip()
        self.make_artifact("c", decision="skip")
        with patch.dict(os.environ, {"HUB_INSPECT_SHA": ""}):
            with self.assertRaisesRegex(ValueError, "HUB_INSPECT_SHA is required"):
                self.run_publish(self.clone("no-inspection-sha"))
        self.assertEqual(vc.read_json(self.state)["prs"], prior)
        self.assertEqual(self.remote_tip(), tip)

    def test_skip_at_older_revision_keeps_newer_proposal(self):
        self.make_artifact("c")
        self.run_publish(self.clone())
        tip = self.remote_tip()
        hub_sha = self.advance_default_to_b()
        prior = vc.read_json(self.state)["prs"]
        self.make_artifact("b", decision="skip", base="b")
        with patch.dict(os.environ, {"HUB_INSPECT_SHA": hub_sha}):
            output = self.run_publish(self.clone("older-skip"))
        self.assertIn("Kept the newer proposal", output)
        self.assertEqual(vc.read_json(self.state)["prs"], prior)
        self.assertEqual(self.remote_tip(), tip)

    def open_maintainer_proposal(self):
        write_json(self.state, {"calls": [], "prs": [], "refuse": True})
        output = self.run_publish(self.clone())
        self.assertIn(f"/compare/main...docs-sync/{BATCH}?expand=1", output)
        state = vc.read_json(self.state)
        self.assertEqual(state["prs"], [])
        state["prs"].append(dict(number=21, url="https://example.invalid/21", headRefName=f"docs-sync/{BATCH}",
                                 baseRefName="main", isCrossRepository=False,
                                 author={"login": "synthetic-maintainer"}, body="Opened from compare link"))
        write_json(self.state, state)

    def test_maintainer_proposal_is_refreshed_on_same_day(self):
        self.open_maintainer_proposal()
        first = self.remote_tip()
        self.make_artifact("c")
        try:
            self.run_publish(self.clone("refresh"))
        except ValueError as error:
            self.fail(f"Second publish could not refresh the maintainer proposal: {error}")
        second = self.remote_tip()
        self.assertEqual(git(self.remote, "rev-parse", second + "^"), first)
        state = vc.read_json(self.state)
        self.assertEqual([pr["number"] for pr in state["prs"]], [21])
        self.assertIn(self.revisions["c"][:7], state["prs"][0]["body"])

    def test_maintainer_proposal_is_closed_by_later_skip(self):
        self.open_maintainer_proposal()
        tip = self.remote_tip()
        self.make_artifact("c", decision="skip")
        self.run_publish(self.clone("reconcile"))
        state = vc.read_json(self.state)
        self.assertEqual([pr["number"] for pr in state["prs"]], [])
        close = state["calls"][-1]
        self.assertEqual(close[:3], ["pr", "close", "21"])
        self.assertEqual(close[-1], f"Superseded by `skip` at platform SHA `{self.revisions['c']}` "
                         f"(proposal SHA `{self.revisions['b']}`).\n\n"
                         "Cited evidence is unchanged from the committed base.")
        self.assertEqual(self.remote_tip(), tip)

    def test_manual_older_revision_leaves_newer_pr_and_branch(self):
        self.make_artifact("c")
        self.run_publish(self.clone())
        tip = self.remote_tip()
        prior = vc.read_json(self.state)["prs"]
        self.make_artifact("b")
        output = self.run_publish(self.clone("older"))
        self.assertEqual(self.remote_tip(), tip)
        state = vc.read_json(self.state)
        self.assertEqual(state["prs"], prior)
        self.assertEqual(state["calls"][-1][1], "list")
        self.assertIn("older", output)

    def test_dry_run_leaves_local_checkout_and_open_pr_untouched(self):
        self.run_publish(self.clone())
        tip = self.remote_tip()
        prior = vc.read_json(self.state)
        self.make_artifact("c")
        dry = self.clone("dry")
        head = git(dry, "rev-parse", "HEAD")
        self.run_publish(dry, dry_run=True)
        self.assertEqual(git(dry, "rev-parse", "HEAD"), head)
        self.assertEqual(git(dry, "branch", "--list", "docs-sync/*"), "")
        self.assertEqual(vc.read_json(self.state), prior)
        self.assertEqual(self.remote_tip(), tip)

    def test_rolling_batch_idempotence_new_head_and_superseded_pr(self):
        self.write_platform_snapshot(self.seed, "a")
        earlier = commit(self.seed, "snapshot for earlier batch")
        git(self.seed, "push", str(self.remote), f"{earlier}:refs/heads/docs-sync/2026-11-24")
        write_json(self.state, {"calls": [], "prs": [
            dict(number=2, url="https://example.invalid/2", headRefName="docs-sync/2026-11-24", baseRefName="main",
                 isCrossRepository=False, author={"login": "github-actions"}),
            dict(number=3, url="https://example.invalid/3", headRefName="docs-sync/2026-11-23", baseRefName="main", isCrossRepository=True),
        ]})
        historical = write(self.run / "tree", DOCS / "old-summary.mdx", "---\ntitle: Old\nstatus: draft\n---\n")
        self.run_publish(self.clone())
        first = self.remote_tip()
        calls = vc.read_json(self.state)["calls"]
        self.assertEqual([call[1] for call in calls], ["list", "create", "close"])
        self.assertEqual(calls[-1][2], "2")
        self.assertIn("https://example.invalid/20", calls[-1][-1])
        self.assertIn("already matches", self.run_publish(self.clone("second")))
        self.assertEqual(self.remote_tip(), first)
        self.assertEqual([call[1] for call in vc.read_json(self.state)["calls"][len(calls):]], ["list", "edit"])

        self.make_artifact("c")
        historical.unlink()
        self.run_publish(self.clone("third"))
        second = self.remote_tip()
        self.assertEqual(git(self.remote, "rev-parse", second + "^"), first)
        self.assertEqual(git(self.remote, "ls-tree", "-r", second, "--", str(DOCS / "old-summary.mdx")), "")
        calls = vc.read_json(self.state)["calls"]
        self.assertEqual([call[1] for call in calls[-2:]], ["list", "edit"])
        self.assertEqual(calls[-1][2], "20")
        self.assertIn(self.revisions["c"][:7], calls[-1][-1])

    def test_database_catalog_is_the_only_managed_file_in_its_directory(self):
        catalog = Path("atlas/db/catalog.json")
        write(self.run / "tree", catalog, '{"tables": {}}\n')
        write(self.run / "tree", catalog.with_name("unexpected.json"), "{}\n")
        with self.assertRaisesRegex(ValueError, "unmanaged artifact path"):
            self.run_publish(self.clone())
        (self.run / "tree" / catalog.with_name("unexpected.json")).unlink()
        self.run_publish(self.clone("database"))
        self.assertEqual(git(self.remote, "show", f"{self.remote_tip()}:{catalog}"), '{"tables": {}}')

    def test_path_and_symlink_refusal(self):
        path = self.clone()
        forbidden = write(self.run / "tree", ".github/workflows/forbidden.yml", "forbidden")
        with self.assertRaisesRegex(ValueError, "unmanaged artifact path"):
            self.run_publish(path)
        forbidden.unlink()
        (self.run / "tree" / DOCS / "link.mdx").symlink_to(self.state)
        with self.assertRaisesRegex(ValueError, "symlink refused"):
            self.run_publish(path)

    def test_branch_refusal(self):
        path = self.clone(detached=False)
        with self.assertRaisesRegex(ValueError, "refusing current branch"):
            self.run_publish(path)

    def test_gate_failure_blocks_push(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_publish(self.clone(), fail_gate=True)
        self.assertEqual(git(self.remote, "branch", "--list", "docs-sync/*"), "")
        self.assertEqual([call[1] for call in vc.read_json(self.state)["calls"]], ["list"])

    def test_retry_creates_pr_when_push_succeeded_but_pr_creation_failed(self):
        write_json(self.state, {"calls": [], "prs": [], "transient_failure": True})
        with self.assertRaisesRegex(ValueError, "Temporary API error"):
            self.run_publish(self.clone())
        first = self.remote_tip()
        state = vc.read_json(self.state)
        self.assertEqual(state["prs"], [])
        del state["transient_failure"]
        write_json(self.state, state)
        self.run_publish(self.clone("retry"))
        self.assertEqual(self.remote_tip(), first)
        self.assertEqual([call[1] for call in vc.read_json(self.state)["calls"]], ["list", "create", "list", "create"])

    def test_pr_body_is_bounded_and_reports_omitted_items(self):
        impact = vc.read_json(self.run / "impact.json")
        impact["pr_numbers"] = list(range(1, 1201))
        source = impact["documents"][0]["sources"][0]
        impact["documents"][0]["sources"] = [
            dict(source, ref=f"ref-{i}", new=dict(source["new"], locator="very/long/" + "z" * 1000))
            for i in range(1, 201)
        ]
        body = pr_body(impact, ["fixture gate"])
        self.assertLess(len(body), 32_000)
        self.assertIn("[#1]", body)
        self.assertIn("`ref-1`", body)
        for label, total, listed in (("merged PRs", 1200, body.count("/pull/")),
                                     ("changed sources", 200, body.count(" changed → "))):
            omitted = re.search(rf"and ([1-9][0-9]*) more {label}[^\n]*impact\.json", body)
            self.assertIsNotNone(omitted)
            self.assertEqual(listed + int(omitted[1]), total)
        self.assertIn("fixture gate: passed", body)

    def test_refresh_merges_advanced_default_and_projects_against_it(self):
        historical = write(self.run / "tree", DOCS / "shared.mdx", "---\ntitle: Batch\nstatus: draft\n---\n")
        self.run_publish(self.clone())
        first = self.remote_tip()
        write(self.seed, DOCS / "shared.mdx", "---\ntitle: Default\nstatus: draft\n---\n")
        default = commit(self.seed, "add a page also added by the batch")
        git(self.seed, "push", str(self.remote), "main")
        historical.unlink()
        self.make_artifact("c")
        self.run_publish(self.clone("refresh"))
        latest = self.remote_tip()
        self.assertEqual(git(self.remote, "show", "-s", "--format=%P", latest + "^"), f"{first} {default}")
        self.assertIn("title: Default", git(self.remote, "show", f"{latest}:{DOCS / 'shared.mdx'}"))

    def test_gates_do_not_inherit_this_runs_inputs(self):
        run_env = {"SYNC_INSPECT_DIGEST": "sha256:" + "0" * 64, "HUB_INSPECT_SHA": "f" * 40,
                   "HUB_DRAFT_RESULT": "success", "HUB_DEFAULT_BRANCH": "main",
                   "ANTHROPIC_API_KEY": "fixture", "OPENAI_API_KEY": "fixture",
                   "GITHUB_STEP_SUMMARY": "/tmp/summary.md", "RUN_DIR": "/tmp/run"}
        with patch.dict(os.environ, run_env), patch("automation.sync.publish.subprocess.run") as run:
            Runner(ROOT).gates()
        for call in run.call_args_list:
            self.assertFalse(set(run_env) & set(call.kwargs["env"]), call.args)
            self.assertIn("PATH", call.kwargs["env"])

    def test_write_credentials_are_only_available_to_push_and_gh(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/docs-sync.yml").read_text())
        checkout = workflow["jobs"]["publish"]["steps"][0]
        with self.subTest(surface="checkout"):
            self.assertIs(checkout["with"].get("persist-credentials"), False)
        runner = Runner(ROOT)
        with patch.dict(os.environ, {"GH_TOKEN": "fixture-token", "GITHUB_TOKEN": "fixture-fallback"}), \
                patch("automation.sync.publish.subprocess.run") as run:
            runner.git("status")
            runner.git("push", "origin", "branch")
            runner.gh("pr", "list")
            runner.gates()
        git_env, push_env, gh_env, *gate_envs = [call.kwargs.get("env", os.environ) for call in run.call_args_list]
        for env in (git_env, push_env, *gate_envs):
            self.assertNotIn("GH_TOKEN", env)
            self.assertNotIn("GITHUB_TOKEN", env)
        self.assertFalse(any(key.startswith("GIT_CONFIG_") for key in git_env))
        self.assertIn("http.https://github.com/.extraheader", push_env.values())
        self.assertTrue(any(value.startswith("AUTHORIZATION: basic ") for value in push_env.values()))
        self.assertEqual(gh_env["GH_TOKEN"], "fixture-token")
        self.assertFalse(any(key.startswith("GIT_CONFIG_") for env in gate_envs for key in env))

    def test_actions_pr_refusal_prints_compare_in_summary(self):
        write_json(self.state, {"calls": [], "prs": [], "refuse": True})
        output = self.run_publish(self.clone())
        self.assertTrue(self.remote_tip())
        self.assertIn(f"/compare/main...docs-sync/{BATCH}?expand=1", output)
        self.assertIn("GitHub Actions cannot create pull requests here", self.summary.read_text())

    def test_dry_run_prints_summary_and_diff_without_writes(self):
        output = self.run_publish(self.clone(), dry_run=True)
        self.assertIn("apps/docs/content/docs/test.mdx", output)
        self.assertIn("no model call", output)
        self.assertEqual(git(self.remote, "branch", "--list", "docs-sync/*"), "")
        self.assertEqual(vc.read_json(self.state)["calls"], [])


class RepinHelperInputTest(unittest.TestCase):
    def test_helper_reads_a_multi_chunk_replacement_map(self):
        docs = ROOT / "apps/docs"
        if not (docs / "node_modules").is_dir():
            self.skipTest("apps/docs/node_modules is absent; LikeC4 parser is unavailable")
        source = ROOT / "atlas/models/platform/platform.c4"
        # Far larger than one pipe chunk; unknown owners leave the model unchanged.
        replacements = {f"absent.owner_{index}": {"https://example.invalid/a": "https://example.invalid/b"}
                        for index in range(8000)}
        payload = json.dumps({"replacements": replacements, "demote": []}).encode()
        self.assertGreater(len(payload), 256 * 1024)
        with tempfile.TemporaryDirectory() as temp:
            model = Path(temp).resolve() / "platform.c4"
            shutil.copyfile(source, model)
            result = subprocess.run(["node", str(docs / "scripts/repin-likec4.mjs"), str(model)],
                                    input=payload, capture_output=True, check=False, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(result.stdout.decode(), source.read_text(encoding="utf-8"))
