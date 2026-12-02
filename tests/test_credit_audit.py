"""Pinned credit-audit evidence, reservations, gates, and comparison."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

import test_sync as fixture
from test_providers import HAS_SDKS, Replay, SYNTHETIC
from automation.sync.artifacts import write_json
from automation.sync.evidence import Evidence, SourceDenied, bundles_in, canonical_json, manifest_digest, read_impact
from automation.sync.journal import Budget, find_entry, job_id, journal_history, local_entries, remote_journal_tip
from scripts.validate_docs import extract_mdx

ENV = {
    "PATH": os.environ["PATH"], "GIT_ALLOW_PROTOCOL": "file", "DEV_SPEND_CAP_USD": "off",
    "SPARE_HOLDBACK_ANTHROPIC_USD_PER_DAY": "0", "SPARE_HOLDBACK_OPENAI_USD_PER_DAY": "0",
}
ENABLED = dict(ENV, SPARE_CREDIT_ENABLED="true", EXTERNAL_LLM_ENABLED="true", GITHUB_RUN_ID="1",
               GITHUB_RUN_ATTEMPT="1", SYNC_ANTHROPIC_KEY_PRESENT="true", SYNC_OPENAI_KEY_PRESENT="true")


class AuditTests(unittest.TestCase):
    def setUp(self):
        setup = self.setup = fixture.InspectTests()
        self.addCleanup(setup.doCleanups)
        setup.setUp()
        self.hub = setup.hub
        self.run_dir = setup.path / "audit"
        self.journal = setup.path / "empty.jsonl"
        self.journal.touch()
        for path in ("automation/policy/pricing.json", "apps/agent/prompts/draft.md", "apps/agent/prompts/review.md",
                     "apps/agent/prompts/audit-draft.md", "apps/agent/prompts/audit-review.md"):
            source = fixture.ROOT / path
            target = self.hub / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.exists():
                shutil.copyfile(source, target)
        fixture.git(self.hub, "init", "-b", "main")

    def plan(self, extra=None, *, remote=False):
        from automation.credit.__main__ import plan

        fixture.commit(self.hub, "publish fixture")
        if remote:
            bare = self.setup.path / "hub.git"
            fixture.git(self.setup.path, "init", "--bare", "-b", "main", str(bare))
            fixture.git(self.hub, "remote", "add", "origin", str(bare))
            fixture.git(self.hub, "push", "origin", "HEAD:main")
        with patch.dict(os.environ, ENV | (extra or {}), clear=True):
            result = plan(self.hub, self.setup.repo, self.run_dir, self.journal)
        impact = read_impact(self.run_dir)
        self.env = ENABLED | {"SYNC_INSPECT_DIGEST": manifest_digest(impact)}
        return result, impact

    def test_payload_uses_all_pin_bytes_including_moved_and_typed_sources(self):
        from automation.credit.audit import cited_payload

        self.setup.spec("stable", [fixture.locator("same", "unchanged.ts"), fixture.locator("moved", "rename.ts", 2),
                                   {"kind": "storybook", "ref": "story", "story_id": "test--default"}])
        _, impact = self.plan()
        doc, = impact["documents"]
        bundle = bundles_in(self.run_dir, impact)[doc["doc_id"]]
        evidence = Evidence(self.run_dir, self.hub, impact)
        payload, sensitivity = evidence.checked_payload(doc, bundle, cited_payload)
        items = {source["ref"]: source for source in payload["untrusted_cited_sources"]}
        self.assertEqual(sensitivity, "public")
        self.assertEqual(impact["head"], self.setup.base)
        self.assertEqual(set(items), {"same", "moved", "story"})
        self.assertEqual(items["same"]["text"], "stay\n")
        self.assertEqual(items["moved"]["text"], "move me\n")
        self.assertEqual(items["moved"]["locator"], "rename.ts#L2")
        self.assertEqual(json.loads(items["story"]["text"])["id"], "test--default")
        path = self.run_dir / "excerpts/features-stable.json"
        excerpts = json.loads(path.read_text())
        excerpts["same"] = "unverified bytes"
        write_json(path, excerpts)
        with self.assertRaisesRegex(ValueError, "hash"):
            evidence.checked_payload(doc, bundle, cited_payload)

    def test_payload_denial_precedes_byte_reads(self):
        from automation.credit.audit import cited_payload

        self.setup.spec("stable", [fixture.locator("same", "unchanged.ts")])
        _, impact = self.plan()
        doc, = impact["documents"]
        bundle = bundles_in(self.run_dir, impact)[doc["doc_id"]]
        for repositories in ({}, {fixture.REPOSITORY: "internal_only"}):
            with self.subTest(repositories=repositories):
                write_json(self.hub / fixture.POLICY, {
                    "default_classification": "unknown", "repositories": repositories,
                })
                evidence = Evidence(self.run_dir, self.hub, impact)
                with self.assertRaises(SourceDenied):
                    evidence.checked_payload(doc, bundle, cited_payload)

    def test_plan_skips_oversize_fills_slot_and_quotes_payload_bytes(self):
        from automation.credit.audit import CREDIT_AUDIT, cited_payload
        from automation.sync.draft import call_estimate

        self.setup.spec("alpha", [fixture.locator(f"large-{i}", "unchanged.ts") for i in range(5)])
        self.setup.spec("beta", [fixture.locator("small", "unchanged.ts")])
        env = {"SPARE_MAX_DOCS_PER_RUN": "1", "SYNC_MAX_INPUT_BYTES": "380"}
        summary, impact = self.plan(env)
        inspected = read_impact(self.run_dir / "inspection")
        self.assertEqual({doc["doc_id"]: doc["decision"] for doc in inspected["documents"]},
                         {"features/alpha": "unaffected", "features/beta": "unaffected"})
        self.assertEqual(summary["selected"], ["features/beta"])
        doc, = impact["documents"]
        bundle = bundles_in(self.run_dir, impact)[doc["doc_id"]]
        evidence = Evidence(self.run_dir, self.hub, impact)
        raw = canonical_json(evidence.checked_payload(doc, bundle, cited_payload)[0])
        with patch.dict(os.environ, ENV | env, clear=True):
            budget = Budget(self.hub, {})
            for stage, provider in (("draft", "anthropic"), ("review", "openai")):
                _, _, quote = call_estimate(self.hub, budget, stage, raw, spec=CREDIT_AUDIT,
                                            review_upper_bound=stage == "review")
                self.assertEqual(summary["cost_usd"][provider], float(quote))
            with patch.dict(os.environ, {"SYNC_MAX_INPUT_BYTES": str(len(raw.encode()))}):
                self.assertEqual(canonical_json(cited_payload(evidence, doc, bundle)), raw)
            with patch.dict(os.environ, {"SYNC_MAX_INPUT_BYTES": str(len(raw.encode()) - 1)}):
                with self.assertRaisesRegex(ValueError, "SYNC_MAX_INPUT_BYTES"):
                    cited_payload(evidence, doc, bundle)

    def test_reserve_sums_stages_and_accepts_exact_run_cap(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.reserve import reserve

        self.setup.spec("stable", [fixture.locator("same", "unchanged.ts")])
        _, impact = self.plan()
        doc, = impact["documents"]
        reserved_id = job_id(impact, doc, "draft", spec=CREDIT_AUDIT)
        previous = {reserved_id: dict(
            job_id=reserved_id, job_kind="credit_use", doc_id=doc["doc_id"], source_repository=impact["repository"],
            source_revision=impact["head"], base_revision=impact["base"], batch_date=impact["batch_date"],
            provider="anthropic", estimated_usd=1.01, outcome="succeeded", reservation_owner="1:1",
        )}
        for draft_cost, history, providers in (
            ("1.00", {}, {"anthropic", "openai"}), ("1.01", {}, {"anthropic"}), ("1.01", previous, set()),
        ):
            with (
                self.subTest(draft_cost=draft_cost, resume=bool(history)),
                patch.dict(os.environ, self.env | {"SPARE_MAX_USD_PER_RUN": "2"}, clear=True),
                patch("automation.sync.reserve.remote_journal_tip", return_value=None),
                patch("automation.sync.reserve.journal_history", return_value=history.copy()),
                patch("automation.sync.reserve.call_estimate",
                      side_effect=([("test", "", Decimal(draft_cost))] if not history else [])
                      + [("test", "", Decimal("1"))]),
                patch("automation.sync.reserve.append_to_branch") as append,
            ):
                reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
                entries = append.call_args.args[1]
                self.assertEqual({entry["provider"] for entry in entries.values()}, providers)
                self.assertTrue(all(key.startswith("credit:") for key in entries))

    def test_reserve_respects_sync_holdback(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.reserve import reserve

        self.setup.spec("stable", [fixture.locator("same", "unchanged.ts")])
        self.plan()
        with (
            patch.dict(os.environ, self.env | {"MONTHLY_ANTHROPIC_BUDGET_USD": "1"}, clear=True),
            patch("automation.sync.reserve.remote_journal_tip", return_value=None),
            patch("automation.sync.reserve.journal_history", return_value={}),
            patch("automation.sync.reserve.call_estimate", return_value=("test", "", Decimal("1"))),
            patch("automation.sync.reserve.append_to_branch") as append,
        ):
            reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
        self.assertEqual(append.call_args.args[1], {})

    def test_credit_and_sync_ids_kinds_and_branches_are_disjoint(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.job import DOCS_SYNC

        impact = dict(repository=fixture.REPOSITORY, base="a" * 40, head="a" * 40, input_hash="sha256:" + "0" * 64)
        doc = {"doc_id": "features/stable"}
        entries = {}
        for spec, own, other in ((CREDIT_AUDIT, "docs-audit", "docs-sync"), (DOCS_SYNC, "docs-sync", "docs-audit")):
            self.assertTrue(spec.matches_branch(own + "/2026-04-29"))
            self.assertFalse(spec.matches_branch(other + "/2026-04-29"))
            key = job_id(impact, doc, "draft", spec=spec)
            entries[key] = dict(job_kind=spec.job_kind, doc_id=doc["doc_id"], source_repository=impact["repository"],
                                source_revision=impact["head"], base_revision=impact["base"])
        self.assertEqual(len(entries), 2)
        self.assertEqual(find_entry(entries, impact, doc, "draft", spec=CREDIT_AUDIT)["job_kind"], "credit_use")
        self.assertEqual(find_entry(entries, impact, doc, "draft")["job_kind"], "doc_sync_batch")
        key = job_id(impact, doc, "draft", spec=CREDIT_AUDIT)
        with self.assertRaisesRegex(ValueError, "journal job"):
            find_entry({key: dict(entries[key], job_kind="doc_sync_batch")}, impact, doc, "draft", spec=CREDIT_AUDIT)

    def test_confirmed_credit_reservation_requires_current_holdback(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import draft
        from automation.sync.reserve import reserve

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        _, impact = self.plan(remote=True)
        doc, = impact["documents"]
        client = Mock(side_effect=AssertionError("unexpected provider call"))
        with patch.dict(os.environ, self.env | SYNTHETIC, clear=True):
            reserve(self.run_dir, self.hub, review_key_present=False, spec=CREDIT_AUDIT)
            history = journal_history(self.hub, remote_journal_tip(self.hub))
            self.assertEqual(find_entry(history, impact, doc, "draft", spec=CREDIT_AUDIT)["outcome"], "reserved")
            for setting, value in (
                ("SPARE_HOLDBACK_ANTHROPIC_USD_PER_DAY", "1000"),
                ("SPARE_MAX_USD_PER_RUN", "0"),
            ):
                with self.subTest(setting=setting), patch.dict(os.environ, {setting: value}):
                    result = draft(self.run_dir, self.hub, client_factory=client, spec=CREDIT_AUDIT)
                    self.assertEqual(
                        (result.get("reason"), client.call_count,
                         (self.run_dir / "credit-draft/journal.jsonl").exists()),
                        ("budget_exceeded", 0, False),
                    )

    @unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
    def test_credit_review_rechecks_the_latest_journal(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import draft
        from automation.sync.reserve import reserve

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        _, impact = self.plan(remote=True)
        doc, = impact["documents"]
        replay = Replay(self.setup.base)
        with patch.dict(os.environ, self.env | SYNTHETIC, clear=True):
            reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
            history = journal_history(self.hub, remote_journal_tip(self.hub))
            review_entry = find_entry(history, impact, doc, "review", spec=CREDIT_AUDIT)
            added = dict(review_entry, estimated_usd=100, job_kind="doc_sync_batch")
            confirmed_review = {**history, "other-job": added}
            with patch("automation.sync.draft.journal_history", side_effect=[history, history, confirmed_review]):
                result = draft(self.run_dir, self.hub, client_factory=replay, spec=CREDIT_AUDIT)
        self.assertEqual(result["documents"][doc["doc_id"]], {"draft": "succeeded", "review": "budget_exceeded"})
        self.assertEqual(replay.calls, ["anthropic"])

    @unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
    def test_credit_rechecks_enablement_before_review_send(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import draft
        from automation.sync.reserve import reserve

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        _, impact = self.plan(remote=True)
        doc, = impact["documents"]
        replay = Replay(self.setup.base)

        @contextlib.contextmanager
        def revoke_after_draft(provider, *args):
            with replay(provider, *args) as client:
                yield client
            if provider == "anthropic":
                os.environ.pop("SPARE_CREDIT_ENABLED")

        with patch.dict(os.environ, self.env | SYNTHETIC, clear=True):
            reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
            result = draft(self.run_dir, self.hub, client_factory=revoke_after_draft, spec=CREDIT_AUDIT)
        self.assertEqual(result["documents"][doc["doc_id"]], {"draft": "succeeded", "review": "disabled"})
        self.assertEqual(replay.calls, ["anthropic"])

    @unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
    def test_sync_receipt_cannot_suppress_credit_and_credit_results_are_reusable(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import artifact_names, batch_refs, draft, read_batch_results
        from automation.sync.journal import read_ref_json, result_path
        from automation.sync.publish import Runner, persist_usage
        from automation.sync.reserve import reserve

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        _, impact = self.plan(remote=True)
        doc, = impact["documents"]
        sync_proposal, _, sync_receipt = artifact_names(impact, doc)
        write_json(self.hub / sync_proposal, {"fixture": "sync"})
        write_json(self.hub / sync_receipt, {"input_hash": impact["input_hash"]})
        fixture.commit(self.hub, "seed docs-sync receipt at the same input hash")
        fixture.git(self.hub, "push", "origin", "HEAD:main")

        replay = Replay(self.setup.base)
        with patch.dict(os.environ, self.env | SYNTHETIC, clear=True):
            reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
            result = draft(self.run_dir, self.hub, client_factory=replay, spec=CREDIT_AUDIT)
            self.assertEqual(result["documents"][doc["doc_id"]], {"draft": "succeeded", "review": "succeeded"})
            self.assertEqual(replay.calls, ["anthropic", "openai"])
            persist_usage(self.run_dir, Runner(self.hub), spec=CREDIT_AUDIT)
            tip = remote_journal_tip(self.hub)
            for stage in ("draft", "review"):
                self.assertIsNone(read_ref_json(self.hub, tip, result_path(impact, doc, stage)))
                self.assertIsNotNone(read_ref_json(self.hub, tip, result_path(impact, doc, stage, spec=CREDIT_AUDIT)))
            sync_handoff = self.run_dir / "draft/journal.jsonl"
            self.assertFalse(sync_handoff.parent.exists())
            sync_handoff.parent.mkdir()
            sync_handoff.write_text("unrelated sync handoff\n", encoding="utf-8")
            shutil.rmtree(self.run_dir / "credit-draft")
            self.assertEqual(draft(self.run_dir, self.hub, client_factory=replay, spec=CREDIT_AUDIT), result)
            self.assertEqual(replay.calls, ["anthropic", "openai"])
            self.assertEqual(sync_handoff.read_text(encoding="utf-8"), "unrelated sync handoff\n")

            credit_proposal, _, credit_receipt = artifact_names(impact, doc, spec=CREDIT_AUDIT)
            write_json(self.hub / credit_proposal, {"fixture": "credit"})
            write_json(self.hub / credit_receipt, {"input_hash": impact["input_hash"]})
            fixture.commit(self.hub, "seed credit result at the same input hash")
            fixture.git(self.hub, "push", "origin", "HEAD:main")
            self.assertEqual(list(read_batch_results(self.hub, batch_refs(self.hub), impact, doc)),
                             [({"fixture": "sync"}, None)])
            self.assertEqual(list(read_batch_results(self.hub, batch_refs(self.hub, spec=CREDIT_AUDIT),
                                                     impact, doc, spec=CREDIT_AUDIT)),
                             [({"fixture": "credit"}, None)])

    def test_callable_credit_gates_precede_journal_and_provider_access(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import draft
        from automation.sync.publish import Runner, persist_usage
        from automation.sync.reserve import reserve

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        self.plan(remote=True)
        env = {key: value for key, value in self.env.items() if key != "SYNC_OPENAI_KEY_PRESENT"}
        with patch.dict(os.environ, env, clear=True):
            reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
            history = journal_history(self.hub, remote_journal_tip(self.hub))
        self.assertEqual({entry["provider"] for entry in history.values()}, {"anthropic"})
        with (
            patch("automation.sync.reserve.remote_journal_tip", side_effect=AssertionError("unexpected reserve access")),
            patch("automation.sync.reserve.append_to_branch") as reserve_write,
            patch("automation.sync.publish.read_impact", side_effect=AssertionError("unexpected settlement access")),
            patch("automation.sync.publish.append_to_branch") as settle_write,
        ):
            for flag in ("SPARE_CREDIT_ENABLED", "EXTERNAL_LLM_ENABLED", "SYNC_ANTHROPIC_KEY_PRESENT"):
                env = {key: value for key, value in self.env.items() if key != flag}
                with patch.dict(os.environ, env, clear=True):
                    with self.subTest(stage="reserve", flag=flag):
                        reserve(self.run_dir, self.hub, review_key_present=False, spec=CREDIT_AUDIT)
                    with self.subTest(stage="settle", flag=flag):
                        self.assertEqual(persist_usage(self.run_dir, Runner(self.hub), spec=CREDIT_AUDIT), ({}, {}))
            reserve_write.assert_not_called()
            settle_write.assert_not_called()
        for flag, reason in (
            ("SPARE_CREDIT_ENABLED", "disabled"), ("EXTERNAL_LLM_ENABLED", "disabled"),
            ("ANTHROPIC_API_KEY", "anthropic_key_missing"),
        ):
            env = {key: value for key, value in (self.env | SYNTHETIC).items() if key != flag}
            with self.subTest(stage="draft", flag=flag), patch.dict(os.environ, env, clear=True):
                client = Mock(side_effect=AssertionError("unexpected provider call"))
                with patch("automation.sync.draft.read_impact", side_effect=AssertionError("unexpected draft access")):
                    result = draft(self.run_dir, self.hub, client_factory=client, spec=CREDIT_AUDIT)
                client.assert_not_called()
                self.assertEqual((result["state"], result["reason"]), ("skipped", reason))

    def test_credit_batch_refs_ignore_the_docs_sync_branch_filter(self):
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import batch_refs

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        self.plan(remote=True)
        fixture.git(self.hub, "update-ref", "refs/remotes/origin/docs-audit/2026-04-29", "HEAD")
        branches = self.setup.path / "sync-branches"
        branches.write_text("docs-sync/2026-04-29\n", encoding="utf-8")
        with patch.dict(os.environ, ENV | {"DOCS_SYNC_OPEN_BRANCHES_FILE": str(branches)}, clear=True):
            self.assertEqual(batch_refs(self.hub), [
                "refs/remotes/origin/main", "refs/remotes/origin/docs-sync/2026-04-29",
            ])
            self.assertEqual(batch_refs(self.hub, spec=CREDIT_AUDIT), [
                "refs/remotes/origin/main", "refs/remotes/origin/docs-audit/2026-04-29",
            ])

    @unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
    def test_replay_reserves_and_drafts_without_reusing_sync_jobs(self):
        from automation.credit.__main__ import main
        from automation.credit.audit import CREDIT_AUDIT
        from automation.sync.draft import draft

        self.setup.spec("review", [fixture.locator("edit", "unchanged.ts", 1)])
        _, impact = self.plan(remote=True)
        flags = ["--run-dir", str(self.run_dir), "--hub-root", str(self.hub)]
        with patch.dict(os.environ, self.env, clear=True):
            self.assertEqual(main(["reserve", *flags]), 0)
            history = journal_history(self.hub, remote_journal_tip(self.hub))
        doc, = impact["documents"]
        self.assertEqual({entry["outcome"] for entry in history.values()}, {"reserved"})
        for stage in ("draft", "review"):
            self.assertIsNotNone(find_entry(history, impact, doc, stage, spec=CREDIT_AUDIT))
            self.assertIsNone(find_entry(history, impact, doc, stage))
            self.assertNotEqual(job_id(impact, doc, stage, spec=CREDIT_AUDIT), job_id(impact, doc, stage))
        replay = Replay(self.setup.base)
        with (
            patch.dict(os.environ, self.env | SYNTHETIC, clear=True),
            patch("automation.credit.__main__.draft",
                  side_effect=lambda *args, **kwargs: draft(*args, **kwargs, client_factory=replay)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(main(["draft", *flags]), 0)
        self.assertEqual(replay.calls, ["anthropic", "openai"])
        self.assertEqual({entry["job_kind"] for entry in history.values()}, {"credit_use"})
        entries = local_entries(self.run_dir / "credit-draft/journal.jsonl")
        self.assertEqual(set(entries), set(history))
        self.assertEqual({(entry["job_kind"], entry["outcome"]) for entry in entries.values()},
                         {("credit_use", "succeeded")})
        payload = json.loads(replay.requests[0]["body"]["messages"][0]["content"])
        self.assertEqual(payload["untrusted_cited_sources"][0]["text"], "stay\n")


class GateTests(unittest.TestCase):
    def test_disabled_cli_gates_prevent_journal_and_provider_calls(self):
        from automation.credit.__main__ import main

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            run = root / "not-created"
            flags = ["--run-dir", str(run), "--hub-root", str(root)]
            client = Mock(side_effect=AssertionError("unexpected provider call"))
            with (
                patch("automation.credit.__main__.reserve", side_effect=AssertionError("unexpected journal write")),
                patch("automation.credit.__main__.draft", side_effect=client),
            ):
                for disabled in ("SPARE_CREDIT_ENABLED", "EXTERNAL_LLM_ENABLED", "SYNC_ANTHROPIC_KEY_PRESENT"):
                    with self.subTest(stage="reserve", disabled=disabled), patch.dict(
                        os.environ, ENABLED | {disabled: "false"}, clear=True,
                    ):
                        self.assertEqual(main(["reserve", *flags]), 0)
                for disabled in ("SPARE_CREDIT_ENABLED", "EXTERNAL_LLM_ENABLED", "ANTHROPIC_API_KEY"):
                    with self.subTest(stage="draft", disabled=disabled), patch.dict(
                        os.environ, ENABLED | SYNTHETIC | {disabled: ""}, clear=True,
                    ):
                        self.assertEqual(main(["draft", *flags]), 0)
            client.assert_not_called()
            self.assertFalse(run.exists())

    def test_reserve_requires_openai_presence_for_review(self):
        from automation.credit.__main__ import main

        with tempfile.TemporaryDirectory() as temp, patch("automation.credit.__main__.reserve") as reserve:
            flags = ["--run-dir", temp, "--hub-root", temp]
            for value, enabled in (("false", False), ("true", True)):
                with self.subTest(value=value), patch.dict(
                    os.environ, ENABLED | {"SYNC_OPENAI_KEY_PRESENT": value}, clear=True,
                ):
                    self.assertEqual(main(["reserve", *flags]), 0)
                    self.assertIs(reserve.call_args.kwargs["review_key_present"], enabled)


class LegacyJournalTests(unittest.TestCase):
    def test_legacy_lookup_only_recovers_correctly_typed_sync_records(self):
        from automation.credit.audit import CREDIT_AUDIT

        impact = dict(repository=fixture.REPOSITORY, base="a" * 40, head="b" * 40, input_hash="sha256:" + "c" * 64)
        doc = {"doc_id": "features/stable"}
        key = "sync:2026-04-29:features-stable:" + "c" * 16 + ":draft"
        record = dict(job_id=key, job_kind="doc_sync_batch", doc_id=doc["doc_id"],
                      source_repository=impact["repository"], source_revision=impact["head"],
                      base_revision=impact["base"], batch_date="2026-04-29")
        self.assertEqual(find_entry({key: record}, impact, doc, "draft"), record)
        wrong_kind = {key: dict(record, job_kind="credit_use")}
        self.assertIsNone(find_entry(wrong_kind, impact, doc, "draft"))
        self.assertIsNone(find_entry(wrong_kind, impact, doc, "draft", spec=CREDIT_AUDIT))


class ComparisonTests(unittest.TestCase):
    def test_compare_requires_typed_segments_and_explicit_heading_boundaries(self):
        from automation.credit.audit import compare_page
        from automation.render import render_source

        rev = "a" * 40
        source = dict(ref="roles", kind="git", repository=fixture.REPOSITORY, revision=rev,
                      path="roles.ts", start_line=1)
        bundle = dict(target_doc_id="features/stable", bundle_id="stable", revision=rev, sources=[source])
        cited = render_source(source)
        review = {"verdicts": [
            {"section_index": 0, "claim_index": 0, "verdict": "verified", "source_refs": ["roles"]},
        ]}
        component = '<TraceLayer layer="api" />'
        cases = (
            ("inline code", f"## Admin\n\n- {component} Can update records. {cited}",
             f"## Admin\n\n- `{component}` Can update records. {cited}",
             f"Admin: {component} Can update records.",
             {"headings": ["## Admin"], "labels": [],
              "body": [["component", component], ["text", " Can update records."]]}),
            ("nested heading", f"## Admin: Support\n\n- Can update records. {cited}",
             f"## Admin\n\n### Support\n\n- Can update records. {cited}",
             "Admin: Support: Can update records.",
             {"headings": ["## Admin: Support"], "labels": [], "body": [["text", "Can update records."]]}),
        )
        for name, exact, collision, ambiguous, context in cases:
            exact_parsed, collision_parsed = extract_mdx([exact, collision])
            for page, parsed, claim_text, expected in (
                (collision, collision_parsed, ambiguous, ["unsupported"]),
                (collision, collision_parsed, "claim-context " + json.dumps(context), ["unsupported"]),
                (exact, exact_parsed, "claim-context " + json.dumps(context), []),
            ):
                with self.subTest(case=name, claim_text=claim_text, expected=expected):
                    proposal = dict(doc_id="features/stable", bundle_id="stable", title="Fixture", status="draft",
                                    source_revision=rev, unknowns=[], review_required=True,
                                    sections=[{"heading": "Claims", "claims": [
                                        {"text": claim_text, "source_refs": ["roles"]},
                                    ]}])
                    actions = compare_page(page, parsed, proposal, review, bundle=bundle)
                    self.assertEqual([action["reason"] for action in actions], expected)

    def test_compare_preserves_role_headings_and_rendered_qualifiers(self):
        from automation.credit.audit import compare_page
        from automation.render import render_source

        rev = "a" * 40
        source = dict(ref="roles", kind="git", repository=fixture.REPOSITORY, revision=rev,
                      path="roles.ts", start_line=1)
        bundle = dict(target_doc_id="features/stable", bundle_id="stable", revision=rev, sources=[source])
        cited = render_source(source)
        context = {"headings": ["## Admin"], "labels": [],
                   "body": [["component", '<TraceLayer layer="api" />'], ["text", " Can update records."]]}
        supported_text = "claim-context " + json.dumps(context)
        proposal = dict(doc_id="features/stable", bundle_id="stable", title="Fixture", status="draft",
                        source_revision=rev, unknowns=[], review_required=True,
                        sections=[{"heading": "Claims", "claims": [{"text": supported_text, "source_refs": ["roles"]}]}])
        review = {"verdicts": [
            {"section_index": 0, "claim_index": 0, "verdict": "verified", "source_refs": ["roles"]},
        ]}
        page = (f'## Admin\n\n- <TraceLayer layer="api" /> Can update records. {cited}\n'
                f'- <TraceLayer layer="database" /> Can update records. {cited}\n\n'
                f'## Viewer\n\n- <TraceLayer layer="api" /> Can update records. {cited}\n')
        parsed, = extract_mdx([page])
        actions = compare_page(page, parsed, proposal, review, bundle=bundle)
        self.assertEqual([(item["line"], item["text"]) for item in actions], [
            (4, 'Admin: <TraceLayer layer="database" /> Can update records.'),
            (8, 'Viewer: <TraceLayer layer="api" /> Can update records.'),
        ])
        with self.assertRaisesRegex(TypeError, "required keyword-only argument: 'bundle'"):
            compare_page(page, parsed, proposal, review)
        jsx_page = page.replace("## Admin", "<h2>Admin</h2>").replace("## Viewer", "<h2>Viewer</h2>")
        parsed, = extract_mdx([jsx_page])
        jsx_claim = {"text": "claim-context " + json.dumps(dict(context, headings=["<h2>Admin</h2>"])),
                     "source_refs": ["roles"]}
        jsx_proposal = dict(proposal, sections=[{"heading": "Claims", "claims": [jsx_claim]}])
        actions = compare_page(jsx_page, parsed, jsx_proposal, review, bundle=bundle)
        self.assertEqual([item["line"] for item in actions], [4, 8])

    def test_compare_requires_exact_visible_text_citations_and_verified_review(self):
        from automation.credit.audit import compare_page
        from automation.render import render_source

        repository, rev = fixture.REPOSITORY, "a" * 40
        src = dict(ref="first", kind="git", repository=repository, revision=rev, path="first.ts", start_line=1)
        another = dict(src, ref="second", path="second.ts")
        bundle = {"target_doc_id": "features/stable", "bundle_id": "stable", "revision": rev,
                  "sources": [src, another]}
        cited = render_source(src)
        other = render_source(another)
        supported = f"- **Reads** `first`. {cited}"
        context = {"headings": [], "labels": [], "body": [["text", "Reads "], ["code", "first"], ["text", "."]]}
        page = (f"{supported}\n- Writes first. {cited}\n"
                f"- **Reads** `first`. {cited} {other}\n- **Reads** `first`. {other}\n")
        proposal = dict(doc_id="features/stable", bundle_id="stable", title="Fixture", status="draft",
                        source_revision=rev, unknowns=[], review_required=True, sections=[{"heading": "Claims", "claims": [
            {"text": "claim-context " + json.dumps(context), "source_refs": ["first"]},
            {"text": "Writes first.", "source_refs": ["first"]},
            {"text": "Unknown behavior.", "source_refs": ["first"]},
            {"text": "Blocked behavior.", "source_refs": ["first"]},
        ]}])
        review = {"verdicts": [
            {"section_index": 0, "claim_index": i, "verdict": state, "source_refs": ["first"]}
            for i, state in enumerate(("verified", "needs_revision", "unknown", "blocked"))
        ]}
        parsed, = extract_mdx([page])
        actions = compare_page(page, parsed, proposal, review, bundle=bundle)
        self.assertEqual([(item["reason"], item["text"]) for item in actions],
                         [("unsupported", "Writes first."), ("unsupported", "Reads first."),
                          ("unsupported", "Reads first."),
                          ("needs_revision", "Writes first."), ("unknown", "Unknown behavior."),
                          ("blocked", "Blocked behavior.")])
        parsed, = extract_mdx([supported])
        clean_proposal = dict(proposal, sections=[{"heading": "Claims", "claims": proposal["sections"][0]["claims"][:1]}])
        clean_review = {"verdicts": review["verdicts"][:1]}
        self.assertEqual(compare_page(supported, parsed, clean_proposal, clean_review, bundle=bundle), [])
        prose = supported.replace("`first`", "first")
        prose_parsed, = extract_mdx([prose])
        prose_proposal = dict(clean_proposal, sections=[{"heading": "Claims", "claims": [
            {"text": "Reads first.", "source_refs": ["first"]},
        ]}])
        self.assertEqual(compare_page(prose, prose_parsed, prose_proposal, clean_review, bundle=bundle), [])
        incomplete = {"verdicts": [dict(clean_review["verdicts"][0], source_refs=[])]}
        actions = compare_page(supported, parsed, clean_proposal, incomplete, bundle=bundle)
        self.assertEqual([item["reason"] for item in actions], ["unsupported"])
        with self.assertRaisesRegex(ValueError, "coordinates"):
            compare_page(supported, parsed, clean_proposal, clean_review, bundle=dict(bundle, bundle_id="wrong"))
