"""Pin the daily job's outputs and exercise a second job namespace."""

from contextlib import nullcontext, redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime
from functools import partial
import io
import os
import shutil
import sys
import unittest
from unittest.mock import Mock, patch

import test_sync as sync_fixture
from test_providers import ROOT, SETTINGS, make_run
from automation.providers import Result
from automation.sync import draft as draft_pipeline
from automation.sync.artifacts import write_json
from automation.sync.draft import batch_refs, call_estimate
from automation.sync.evidence import manifest_digest, read_impact, snapshot_directory
from automation.sync.job import DOCS_SYNC
from automation.sync.journal import Budget, branch_entries, find_entry, job_id, journal_entry
from automation.sync.publish import batch_branch
from automation.sync.reserve import reserve


DRAFT_ID = (
    "sync:daf4d4697e5838182967a012ceaa2541aee473c0c9e4ef7b23c9d43a7ecbe1f2:"
    "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc:draft"
)
DOC = {"doc_id": "features/review"}
IMPACT = {
    "base": "a" * 40, "head": "b" * 40, "input_hash": "sha256:" + "c" * 64,
    "repository": "hjung3113/analytics-platform", "batch_date": "2026-11-25", "pr_numbers": [5],
}


class JobSpecTests(unittest.TestCase):
    def fixture(self, case):
        self.addCleanup(case.doCleanups)
        case.setUp()
        return case

    def reserve_run(self, inspect, run, remote, *, spec=DOCS_SYNC):
        sync_fixture.git(inspect.hub, "init", "-b", "main")
        sync_fixture.git(inspect.hub, "remote", "add", "origin", str(remote))
        settings = dict(SETTINGS, GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1",
                        SYNC_INSPECT_DIGEST=manifest_digest(read_impact(run)))
        with patch.dict(os.environ, settings, clear=True):
            reserve(run, inspect.hub, review_key_present=True, spec=spec)
        return settings

    def test_cli_validates_snapshots_cited_only_by_unaffected_documents(self):
        inspect = self.fixture(sync_fixture.InspectTests())
        endpoints = sync_fixture.git(inspect.repo, "show", f"{inspect.base}:{inspect.endpoint}")
        (inspect.repo / inspect.endpoint).write_text(endpoints + "\n", encoding="utf-8")
        inspect.head = sync_fixture.commit(inspect.repo, "restore endpoint evidence")
        sync_fixture.git(inspect.repo, "update-ref", "refs/remotes/origin/main", inspect.head)
        inspect.spec("a-unaffected", [dict(ref="endpoint", kind="endpoint", endpoint_id="find")])
        inspect.spec("review", [sync_fixture.locator("edit", "edited.ts", 2)])
        for relative in ("automation/policy/pricing.json", "apps/agent/prompts/draft.md", "apps/agent/prompts/review.md"):
            path = inspect.hub / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, path)
        run = inspect.path / "run"
        impact = sync_fixture.inspect(inspect.repo, sync_fixture.REPOSITORY, inspect.head,
                                      inspect.hub, run, sync_fixture.BATCH)
        self.assertEqual([(doc["decision"], doc["sources"][0]["kind"]) for doc in impact["documents"]],
                         [("unaffected", "endpoint"), ("review", "git")])
        publish = self.fixture(sync_fixture.PublishTests())
        settings = self.reserve_run(inspect, run, publish.remote)
        snapshot = snapshot_directory(run, impact, "new") / "endpoints.json"
        depth = 10_000
        snapshot.write_text("[" * depth + "0" + "]" * depth, encoding="utf-8")

        client_factory = Mock(return_value=nullcontext(None))
        offline_draft = partial(draft_pipeline.draft, client_factory=client_factory)
        argv = ["draft", "--run-dir", str(run), "--hub-root", str(inspect.hub)]
        with patch.dict(os.environ, settings, clear=True), patch("sys.argv", argv), patch.object(
            draft_pipeline, "draft", offline_draft,
        ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as stderr:
            exit_code = draft_pipeline.main()
        self.assertEqual((exit_code, client_factory.call_count), (2, 0))
        self.assertEqual(stderr.getvalue(), "draft: failed — could not write a safe draft artifact\n")

    def test_daily_job_matches_pre_refactor_outputs(self):
        with patch("automation.sync.journal.now", return_value=datetime.fromisoformat("2026-11-25T12:00:00+09:00")):
            entry = journal_entry(IMPACT, DOC, "anthropic", Result("model"), "public", 1.25, None, spec=DOCS_SYNC)
        self.assertEqual(job_id(IMPACT, DOC, "draft", spec=DOCS_SYNC), DRAFT_ID)
        self.assertEqual(entry, {
            "job_id": DRAFT_ID, "job_kind": "doc_sync_batch", "source_repository": "hjung3113/analytics-platform",
            "source_revision": "b" * 40, "base_revision": "a" * 40, "batch_date": "2026-11-25",
            "doc_id": "features/review", "pr_numbers": [5], "recorded_at": "2026-11-25T12:00:00+09:00",
            "provider": "anthropic", "model": "model", "input_tokens": 0, "output_tokens": 0,
            "cached_tokens": 0, "cache_write_tokens": 0, "estimated_usd": 1.25, "result_hash": None,
            "sensitivity": "public", "outcome": "succeeded",
        })

        publish = self.fixture(sync_fixture.PublishTests())
        checkout = publish.clone()
        publish.run_publish(checkout)
        git = sync_fixture.git
        self.assertEqual(git(checkout, "symbolic-ref", "--short", "HEAD"), "docs-sync/2026-11-25")
        git(checkout, "update-ref", "refs/remotes/origin/docs-audit/2026-11-30", "HEAD")
        git(checkout, "update-ref", "refs/remotes/origin/docs-sync/2026-11-01", "HEAD")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(batch_refs(checkout, spec=DOCS_SYNC), [
                "refs/remotes/origin/main", "refs/remotes/origin/docs-sync/2026-11-25",
                "refs/remotes/origin/docs-sync/2026-11-01",
            ])

        inspect = self.fixture(sync_fixture.InspectTests())
        inspect.spec("unaffected", [sync_fixture.locator("same", "unchanged.ts", 1)])
        run = make_run(inspect)
        git(inspect.hub, "init", "-b", "main")
        git(inspect.hub, "remote", "add", "origin", str(publish.remote))
        settings = {"GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1", "SYNC_INSPECT_DIGEST": manifest_digest(read_impact(run))}
        with patch.dict(os.environ, settings, clear=True):
            reserve(run, inspect.hub, review_key_present=True, spec=DOCS_SYNC)
            for stage, expected in (("draft", "fixture draft"), ("review", "fixture review")):
                (inspect.hub / "apps/agent/prompts" / f"{stage}.md").write_text(expected, encoding="utf-8")
                _, prompt, _ = call_estimate(inspect.hub, Budget(inspect.hub, {}), stage, "fixture", spec=DOCS_SYNC)
                self.assertEqual(prompt, expected)

        git(inspect.hub, "fetch", "origin", "refs/heads/sync-journal:refs/remotes/origin/sync-journal")
        selected = sorted(
            (entry["doc_id"], entry["provider"], entry["estimated_usd"])
            for _, entries in branch_entries(inspect.hub).values() for entry in entries.values()
        )
        self.assertEqual(selected, [("features/review", "anthropic", 0.877825), ("features/review", "openai", 0.491295)])

    def test_second_job_uses_its_own_journal_and_batch_branches(self):
        toy = replace(DOCS_SYNC, job_kind="manual", job_id_prefix="toy", batch_ref_prefix="toy/",
                      branch_format="toy/audit-{date}", enablement=lambda operation: True)
        key = (
            "toy:daf4d4697e5838182967a012ceaa2541aee473c0c9e4ef7b23c9d43a7ecbe1f2:"
            "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc:draft"
        )
        entry = journal_entry(IMPACT, DOC, "anthropic", Result("model"), "public", 1.25, None, spec=toy)
        self.assertEqual((entry["job_id"], entry["job_kind"]), (key, "manual"))
        self.assertEqual(find_entry({key: entry}, IMPACT, DOC, "draft", spec=toy), entry)
        self.assertIsNone(find_entry({key: entry}, IMPACT, DOC, "draft"))

        publish = self.fixture(sync_fixture.PublishTests())
        checkout = publish.clone()
        branch = batch_branch("2026-11-25", spec=toy)
        self.assertEqual(branch, "toy/audit-2026-11-25")
        for ref in (branch, "toy/2026-11-25", "docs-sync/2026-11-24"):
            sync_fixture.git(checkout, "update-ref", f"refs/remotes/origin/{ref}", "HEAD")
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(batch_refs(checkout, spec=toy), [
                "refs/remotes/origin/main", "refs/remotes/origin/toy/audit-2026-11-25",
            ])

        inspect = self.fixture(sync_fixture.InspectTests())
        run = make_run(inspect)
        impact = read_impact(run)

        def build_payload(evidence, doc, bundle):
            return evidence.payload(doc, bundle)

        toy = replace(toy, payload=build_payload)
        settings = self.reserve_run(inspect, run, publish.remote, spec=toy)
        proposal = {
            "doc_id": "features/review", "bundle_id": "review", "title": "Fixture proposal", "status": "draft",
            "source_revision": inspect.head, "review_required": True, "unknowns": [],
            "sections": [{"heading": "Evidence", "claims": [{"text": "Fixture claim", "source_refs": ["edit"]}]}],
        }

        def draft_adapter(client, *, model, system, data):
            # Metadata outside input_hash changes while the excerpt and job ID stay valid.
            write_json(run / "impact.json", dict(impact, pr_numbers=[6]))
            return Result(model, value=proposal)

        adapters = {
            "draft": Mock(side_effect=draft_adapter),
            "review": Mock(return_value=Result("gpt-6.2-sol", failure="provider_error")),
        }
        providers = {stage: (*draft_pipeline.PROVIDERS[stage][:2], adapter) for stage, adapter in adapters.items()}
        with patch.dict(os.environ, settings, clear=True), patch.dict(draft_pipeline.PROVIDERS, providers):
            status = draft_pipeline.draft(run, inspect.hub, spec=toy, client_factory=lambda *args: nullcontext(None))
        adapters["draft"].assert_called_once()
        adapters["review"].assert_not_called()
        self.assertEqual(status["documents"]["features/review"],
                         {"draft": "succeeded", "review": "source_unavailable"})
