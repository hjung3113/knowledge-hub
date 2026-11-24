"""Deterministic sync, inert rendering and local-only publishing fixtures."""

import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from automation.collectors.bundle import vc
from automation.collectors.snapshot import collect_snapshots
from automation.render import render_proposal
from automation.sync.artifacts import input_hash, write_json
from automation.sync.inspect import inspect
from automation.sync.pages import DOCS
from automation.sync.publish import Runner, publish


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "hjung3113/analytics-platform"
BATCH = "2026-11-25"
SNAPSHOTS = Path("atlas/snapshots/analytics-platform")
POLICY = Path("automation/policy/sources.json")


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

    def test_publish_repin_sources_pages_catalog_and_summary_deterministically(self):
        self.spec("stable", [locator("moved", "rename.ts", 2, 2), locator("same", "unchanged.ts", 1),
                             dict(ref="story", kind="storybook", story_id="test--default")])
        self.spec("review", [locator("edit", "edited.ts", 2), dict(ref="endpoint", kind="endpoint", endpoint_id="find")])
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
        stable_page.write_bytes(stable_text.encode())
        review_page = self.hub / DOCS / "features/review.mdx"
        review_page.write_bytes((opening + changed + "\r\n").encode())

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
                         opening.replace(self.base, self.head).replace("2026-11-24", BATCH)
                         + examples
                         + moved.replace(self.base, self.head).replace("rename.ts", "moved.ts").replace("L2-L2", "L3-L3")
                         + "\r\n" + story.replace(self.base, self.head) + "\r\n")
        self.assertEqual((tree / review_page.relative_to(self.hub)).read_bytes().decode(),
                         opening.replace("status: verified", "status: draft").replace(self.base, self.head)
                         .replace("verified_at: '2026-11-24'\r\n", "") + changed.replace(self.base, self.head)
                         .replace('status="verified"', 'status="unknown"') + "\r\n")
        node = vc.read_json(tree / "atlas/catalog/review.json")["nodes"][0]
        self.assertEqual((node["status"], node["verified_at"]), ("unknown", None))
        self.assertIn(f"{self.base[:7]}..{self.head[:7]}", node["reason"])
        summary = tree / DOCS / f"decisions-operations/sync-log/{BATCH}-features-review.mdx"
        self.assertTrue(summary.exists())
        self.assertIn("PR &#35;5", summary.read_text())
        self.assertIn("Story IDs were not re-verified", (result / "summary.md").read_text())
        second = self.path / "second"
        inspect(self.repo, REPOSITORY, self.head, self.hub, second, BATCH)
        self.assertEqual({path.relative_to(result): path.read_bytes() for path in result.rglob("*") if path.is_file()},
                         {path.relative_to(second): path.read_bytes() for path in second.rglob("*") if path.is_file()})

    def test_missing_overrides_review_and_writes_only_reports(self):
        self.spec("missing", [locator("gone", "edited.ts", 4)])
        self.spec("changed", [locator("edit", "edited.ts", 2)])
        out = self.path / "result"
        report = inspect(self.repo, REPOSITORY, self.head, self.hub, out, BATCH)
        self.assertEqual(report["decision"], "hold")
        self.assertEqual({file.name for file in out.iterdir()}, {"impact.json", "summary.md"})
        self.assertIn("A maintainer must re-pin this document by hand", (out / "summary.md").read_text())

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
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.base)
        with self.assertRaisesRegex(ValueError, "origin/main"):
            inspect(self.repo, REPOSITORY, self.head, self.hub, self.path / "refused", BATCH)


class RenderTests(unittest.TestCase):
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
        return self._call(self.gh_executable, *args, check=check)

    def gates(self):
        if self.fail_gate:
            raise subprocess.CalledProcessError(1, "gate")
        return ["fixture gate"]


class PublishTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        self.remote = self.path / "remote.git"
        self.remote.mkdir()
        git(self.remote, "init", "--bare", "-b", "main")
        seed = self.path / "seed"
        seed.mkdir()
        git(seed, "init", "-b", "main")
        policy(seed)
        write(seed, DOCS / "test.mdx", "---\ntitle: Base\nstatus: draft\n---\n")
        commit(seed, "base")
        git(seed, "push", str(self.remote), "main")
        self.run = self.path / "run"
        self.state = self.path / "gh-state.json"
        self.summary = self.path / "step-summary"
        self.gh = write(self.path, "gh", """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
file = Path(os.environ["FAKE_GH_STATE"])
state = json.loads(file.read_text())
verb = sys.argv[2]
state["calls"].append(sys.argv[1:])
if verb == "list":
    print(json.dumps(state["prs"]))
elif verb == "create":
    if state.get("refuse"):
        print("GraphQL: GitHub Actions is not permitted to create or approve pull requests", file=sys.stderr)
        file.write_text(json.dumps(state))
        sys.exit(1)
    pr = {"number": 20, "url": "https://example.invalid/20", "headRefName": sys.argv[sys.argv.index("--head")+1],
          "baseRefName": "main", "isCrossRepository": False}
    state["prs"].append(pr)
    print(pr["url"])
elif verb == "close":
    state["prs"] = [pr for pr in state["prs"] if pr["number"] != int(sys.argv[3])]
file.write_text(json.dumps(state))
""")
        self.gh.chmod(0o755)
        write_json(self.state, {"calls": [], "prs": []})
        env = patch.dict(os.environ, {"FAKE_GH_STATE": str(self.state), "GITHUB_STEP_SUMMARY": str(self.summary),
                                      "GITHUB_REPOSITORY": "example/hub", "HUB_DEFAULT_BRANCH": "main"})
        env.start()
        self.addCleanup(env.stop)
        self.make_artifact("b")

    def make_artifact(self, letter):
        old = dict(ref="source", kind="git", revision="a" * 40, repository=REPOSITORY,
                   content_hash="sha256:" + "a" * 64, locator="src/a.ts#L2", path="src/a.ts", start_line=2)
        new = dict(old, revision=letter * 40, content_hash="sha256:" + letter * 64)
        impact = dict(batch_date=BATCH, repository=REPOSITORY, base=old["revision"], head=new["revision"], commits=[],
                      changed_paths=[], pr_numbers=[], decision="publish", remove_paths=[],
                      storybook=dict(carried_forward=False, observed_revision=None, reverified=False),
                      documents=[dict(doc_id="features/test", decision="review", sources=[
                          dict(ref="source", kind="git", classification="changed", old=old, new=new),
                      ])])
        impact["input_hash"] = input_hash(impact)
        write_json(self.run / "impact.json", impact)
        write(self.run / "tree", DOCS / "test.mdx", f"---\ntitle: Update {letter}\nstatus: draft\n---\n")

    def clone(self, name="checkout", *, detached=True):
        path = self.path / name
        git(self.path, "clone", str(self.remote), str(path))
        if detached:
            git(path, "switch", "--detach")
        return path

    def run_publish(self, path, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            publish(self.run, path, runner=FakeGitHubRunner(path, self.gh, fail_gate=kwargs.pop("fail_gate", False)), **kwargs)
        return output.getvalue()

    def remote_tip(self):
        return git(self.remote, "rev-parse", f"refs/heads/docs-sync/{BATCH}")

    def test_rolling_batch_idempotence_new_head_and_superseded_pr(self):
        write_json(self.state, {"calls": [], "prs": [
            dict(number=2, url="https://example.invalid/2", headRefName="docs-sync/2026-11-24", baseRefName="main", isCrossRepository=False),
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
        self.assertEqual(vc.read_json(self.state)["calls"], calls)

        self.make_artifact("c")
        historical.unlink()
        self.run_publish(self.clone("third"))
        second = self.remote_tip()
        self.assertEqual(git(self.remote, "rev-parse", second + "^"), first)
        self.assertEqual(git(self.remote, "ls-tree", "-r", second, "--", str(DOCS / "old-summary.mdx")), "")
        calls = vc.read_json(self.state)["calls"]
        self.assertEqual([call[1] for call in calls[-2:]], ["list", "edit"])
        self.assertEqual(calls[-1][2], "20")
        self.assertIn("ccccccc", calls[-1][-1])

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
        self.assertEqual(vc.read_json(self.state)["calls"], [])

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
