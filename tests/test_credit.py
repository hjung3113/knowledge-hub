"""Budget boundaries, pinned audit manifests and offline spare-credit planning."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import tracemalloc
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import test_sync as fixture
from automation.sync.artifacts import write_json
from automation.sync.evidence import manifest_digest, read_impact
from scripts import validate_contracts as vc

ROOT = fixture.ROOT
BATCH = date(2026, 4, 29)
ZERO_HOLDBACK = {
    "SPARE_HOLDBACK_ANTHROPIC_USD_PER_DAY": "0",
    "SPARE_HOLDBACK_OPENAI_USD_PER_DAY": "0",
}
ONE_TICK_DOC = ZERO_HOLDBACK | {"SYNC_MAX_DOCS_PER_RUN": "1", "SYNC_MAX_INPUT_BYTES": "1000"}


class BudgetTests(unittest.TestCase):
    def test_credit_budget_is_distinct_from_the_base_reservation_predicate(self):
        from automation.credit.budget import CreditBudget
        from automation.sync.journal import Budget

        cost = Decimal("1")
        env = {"SYNC_MAX_DOCS_PER_RUN": "0", "DEV_SPEND_CAP_USD": "off", "MONTHLY_OPENAI_BUDGET_USD": "1"}
        with patch.dict(os.environ, env, clear=True):
            daily = Budget(ROOT, {})
            credit = CreditBudget(ROOT, {})
            self.assertTrue(daily.allows("openai", reserve=cost, today=BATCH))
            self.assertFalse(credit.allows("openai", cost=cost, today=BATCH))
            self.assertNotIsInstance(credit, Budget)

    def test_large_input_ceiling_is_quoted_without_a_payload_allocation(self):
        from automation.credit.budget import CreditBudget
        from automation.sync.journal import Budget

        max_bytes = 20_000_000
        env = ONE_TICK_DOC | {"SYNC_MAX_INPUT_BYTES": str(max_bytes)}
        with patch.dict(os.environ, env, clear=True), patch.object(Budget, "reserve", return_value=Decimal(1)) as reserve:
            with patch.dict(os.environ, {"SYNC_MAX_INPUT_BYTES": "0"}):
                CreditBudget(ROOT, {})
            overhead_calls = [call.args for call in reserve.call_args_list]
            reserve.reset_mock()

            tracemalloc.start()
            try:
                CreditBudget(ROOT, {})
                _, peak_bytes = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()

            self.assertEqual([call.args for call in reserve.call_args_list],
                             [(provider, model, size + max_bytes) for provider, model, size in overhead_calls])
            self.assertLess(peak_bytes, 5_000_000)

    def test_monthly_boundary_and_reserved_spend(self):
        from automation.credit.budget import CreditBudget

        # OpenAI reserve: (3,048 × $2.50 + 16,000 × $10) / 1M, twice per day.
        env = ONE_TICK_DOC | {"DEV_SPEND_CAP_USD": "off", "MONTHLY_OPENAI_BUDGET_USD": "10.33524"}
        entries = {"pending": dict(provider="openai", batch_date="2026-04-01", estimated_usd=8, outcome="reserved")}
        with patch.dict(os.environ, env, clear=True):
            budget = CreditBudget(ROOT, entries)
            self.assertTrue(budget.allows("openai", Decimal("2"), BATCH))
            self.assertFalse(budget.allows("openai", Decimal("2.01"), BATCH))

    def test_dev_boundary_counts_all_providers_and_cycles_and_off_disables_it(self):
        from automation.credit.budget import CreditBudget

        # Two Anthropic reservations ($0.85429 each) plus two OpenAI ($0.16762 each).
        env = ONE_TICK_DOC | {"DEV_SPEND_CAP_USD": "9.04382"}
        history = {"old": dict(provider="anthropic", batch_date="2025-12-01", estimated_usd=6, outcome="reserved")}
        with patch.dict(os.environ, env, clear=True):
            budget = CreditBudget(ROOT, history)
            self.assertTrue(budget.allows("openai", Decimal("1"), BATCH))
            self.assertFalse(budget.allows("openai", Decimal("1.01"), BATCH))
            self.assertFalse(budget.allows_run({"openai": Decimal("1"), "anthropic": Decimal(".01")}, BATCH))
            with patch.dict(os.environ, {"DEV_SPEND_CAP_USD": "off"}):
                self.assertTrue(CreditBudget(ROOT, history).allows("openai", Decimal("1.01"), BATCH))

    def test_default_holdbacks_shrink_then_reset_on_short_month_billing_day(self):
        from automation.credit.budget import CreditBudget

        env = {
            "SYNC_MAX_DOCS_PER_RUN": "0", "DEV_SPEND_CAP_USD": "off", "OPENAI_BILLING_CYCLE_DAY": "31",
            "ANTHROPIC_BILLING_CYCLE_DAY": "31", "MONTHLY_OPENAI_BUDGET_USD": "62",
            "MONTHLY_ANTHROPIC_BUDGET_USD": "155",
        }
        with patch.dict(os.environ, env, clear=True):
            budget = CreditBudget(ROOT, {})
            for provider, boundary in (("openai", Decimal("60")), ("anthropic", Decimal("150"))):
                with self.subTest(provider=provider):
                    self.assertFalse(budget.allows(provider, boundary, date(2026, 4, 28)))
                    self.assertTrue(budget.allows(provider, boundary, BATCH))
                    self.assertTrue(budget.allows(provider, Decimal(0), date(2026, 4, 30)))
                    self.assertFalse(budget.allows(provider, Decimal(".01"), date(2026, 4, 30)))

    def test_run_caps_and_invalid_environment(self):
        from automation.credit.budget import CreditBudget, run_limits

        for env, expected in (({}, (2, Decimal(15))),
                              ({"SPARE_MAX_DOCS_PER_RUN": "9"}, (2, Decimal(15))),
                              ({"SPARE_MAX_DOCS_PER_RUN": "1", "SPARE_MAX_USD_PER_RUN": "3.25"}, (1, Decimal("3.25")))):
            with self.subTest(env=env), patch.dict(os.environ, env, clear=True):
                self.assertEqual(run_limits(), expected)
        for key, value in (
            ("SPARE_MAX_DOCS_PER_RUN", "-1"), ("SPARE_MAX_USD_PER_RUN", "bad"),
            ("SPARE_MAX_USD_PER_RUN", "NaN"), ("SPARE_HOLDBACK_OPENAI_USD_PER_DAY", "-1"),
            ("SPARE_HOLDBACK_ANTHROPIC_USD_PER_DAY", "bad"), ("OPENAI_BILLING_CYCLE_DAY", "32"),
            ("MONTHLY_OPENAI_BUDGET_USD", "bad"),
        ):
            with self.subTest(key=key, value=value), patch.dict(os.environ, {key: value}, clear=True):
                with self.assertRaises(ValueError):
                    run_limits()
                    CreditBudget(ROOT, {})


class SelectionTests(unittest.TestCase):
    def test_only_unaffected_sorted_by_latest_credit_attempt_then_id(self):
        from automation.credit.select import select_documents

        decisions = dict(a="unaffected", b="unaffected", c="unaffected", d="unaffected",
                         e="unaffected", f="hold", g="review")
        docs = [dict(doc_id=doc_id, decision=decision) for doc_id, decision in reversed(decisions.items())]
        history = {
            str(i): dict(doc_id=doc_id, job_kind=kind, recorded_at=stamp, outcome=outcome)
            for i, (doc_id, kind, stamp, outcome) in enumerate((
                ("d", "credit_use", "2026-04-01T12:00:00+09:00", "failed"),
                ("a", "doc_sync_batch", "2026-04-01T12:00:00+09:00", "succeeded"),
                ("d", "credit_use", "2026-04-03T12:00:00+09:00", "reserved"),
                ("c", "credit_use", "2026-04-02T12:00:00+09:00", "succeeded"),
                ("b", "credit_use", "2026-04-02T03:00:00Z", "skipped"),
            ))
        }
        self.assertEqual([doc["doc_id"] for doc in select_documents({"documents": docs}, history, 4)],
                         ["a", "e", "b", "c"])
        self.assertEqual([doc["doc_id"] for doc in select_documents({"documents": docs}, history, 20)],
                         ["a", "e", "b", "c", "d"])


class ManifestTests(unittest.TestCase):
    def test_contract_gate_and_impact_reader_reject_wrong_input_hash(self):
        valid = vc.read_json(vc.FIXTURES / "credit-audit-manifest.json")
        bundle = vc.FIXTURES / "bundle.json"
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory).resolve()
            path = run / "impact.json"
            write_json(path, valid)
            self.assertEqual(vc.validate_contracts(bundle, credit_audit=path).issues, [])
            self.assertEqual(read_impact(run), valid)

            wrong_hash = "sha256:" + "0" * 64
            self.assertNotEqual(valid["input_hash"], wrong_hash)
            write_json(path, dict(valid, input_hash=wrong_hash))
            with self.assertRaisesRegex(ValueError, "input hash disagrees"):
                read_impact(run)
            self.assertTrue(any("input hash disagrees" in issue
                                for issue in vc.validate_contracts(bundle, credit_audit=path).issues))

    def test_fixture_audit_marks_membership_at_original_pin_and_is_readable(self):
        from automation.credit.manifest import audit_manifest

        result = vc.ValidationResult()
        validator = vc.read_validators(result)["credit_audit_manifest"]
        self.assertEqual(result.issues, [])
        valid = vc.read_json(vc.FIXTURES / "credit-audit-manifest.json")
        invalid = vc.read_json(vc.FIXTURES / "invalid/credit-audit-manifest.json")
        self.assertTrue(validator.is_valid(valid))
        self.assertFalse(validator.is_valid(invalid))

        doc, = valid["documents"]
        source, = doc["sources"]
        head = "b" * 40
        moved = dict(source, classification="moved", new=dict(source["old"], revision=head,
                     path="moved.ts", locator="moved.ts"))
        inspected = dict(valid, head=head, documents=[dict(doc, sources=[moved])], pr_numbers=[7])
        inspected["documents"].append(dict(doc, doc_id="features/other"))
        audit = audit_manifest(inspected, inspected["documents"][:1], valid["batch_date"])
        self.assertEqual(audit, valid)
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory).resolve()
            write_json(run / "impact.json", audit)
            self.assertEqual(read_impact(run), audit)
            wrong_pin = run / "wrong-pin.json"
            write_json(wrong_pin, dict(audit, head=head))
            self.assertIn("credit_audit: source coordinates must match the published pin on both sides",
                          vc.validate_contracts(vc.FIXTURES / "bundle.json", credit_audit=wrong_pin).issues)
        self.assertRegex(manifest_digest(audit), r"^sha256:[0-9a-f]{64}$")
        self.assertNotEqual(manifest_digest(audit), manifest_digest(inspected))


class CLITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve()
        for target in ("automation.providers.transport.provider_client", "automation.sync.draft.provider_client",
                       "socket.create_connection", "socket.socket.connect"):
            self.enterContext(patch(target, side_effect=AssertionError(f"unexpected call: {target}")))

    def invoke(self, run, env, *args, hub=None, platform=None):
        from automation.credit.__main__ import main

        stdout = io.StringIO()
        env = {"PATH": os.environ["PATH"], "GIT_ALLOW_PROTOCOL": "file"} | env
        with (
            patch.dict(os.environ, env, clear=True),
            contextlib.redirect_stdout(stdout),
            patch("automation.credit.__main__.hub_git", side_effect=AssertionError("unexpected Git remote read")),
            patch("automation.sync.journal.hub_git", side_effect=AssertionError("unexpected journal fetch")),
        ):
            result = main(["--hub-root", str(hub or self.path), "--platform-repo", str(platform or self.path),
                           "--run-dir", str(run), *args])
        self.assertEqual(result, 0)
        return stdout.getvalue()

    def test_disabled_exits_without_touching_paths_or_reading_journal(self):
        run = self.path / "disabled"
        self.assertEqual(self.invoke(run, {"SPARE_CREDIT_ENABLED": "false"}, hub=self.path / "missing"), "")
        self.assertFalse(run.exists())

    def published_fixture(self):
        setup = fixture.InspectTests()
        self.addCleanup(setup.doCleanups)
        setup.setUp()
        setup.spec("stable", [fixture.locator("stable", "unchanged.ts")])
        for path in ("automation/policy/pricing.json", "apps/agent/prompts/audit-draft.md",
                     "apps/agent/prompts/audit-review.md"):
            target = setup.hub / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, target)
        fixture.git(setup.hub, "init", "-b", "main")
        return setup

    def test_dry_run_refuses_checkout_paths_and_nonempty_output(self):
        from automation.credit.__main__ import main

        setup = self.published_fixture()
        fixture.commit(setup.hub, "published atlas")
        journal = self.path / "empty.jsonl"
        journal.touch()
        occupied = self.path / "occupied"
        occupied.mkdir()
        (occupied / "keep").touch()
        empty = setup.hub / "empty-run"
        empty.mkdir()
        alias = self.path / "alias"
        alias.symlink_to(setup.hub, target_is_directory=True)
        env = {"PATH": os.environ["PATH"], "GIT_ALLOW_PROTOCOL": "file"}
        runs = [setup.hub, setup.repo, setup.hub / "new-run", setup.repo / "new-run", empty, occupied,
                setup.hub / ".." / setup.repo.name / "other-run", alias / "alias-run"]
        other_case = setup.hub.with_name(setup.hub.name.upper())
        if other_case.exists() and other_case.samefile(setup.hub):
            runs.append(other_case / "case-run")
        for run in runs:
            with self.subTest(run=run):
                with (patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(io.StringIO()),
                      contextlib.redirect_stdout(io.StringIO())):
                    result = main(["--hub-root", str(setup.hub), "--platform-repo", str(setup.repo),
                                   "--run-dir", str(run), "--dry-run", "--journal-file", str(journal)])
                self.assertEqual(result, 2)
                if run not in (setup.hub, setup.repo, empty, occupied):
                    self.assertFalse(run.exists())
        self.assertEqual(list(empty.iterdir()), [])
        self.assertEqual([path.name for path in occupied.iterdir()], ["keep"])

        # A missing parent followed by `..` must not leave that parent behind inside a checkout.
        missing = setup.hub / "missing"
        # A platform argument below its checkout root must still protect the whole checkout.
        subdir = setup.repo / "sub"
        subdir.mkdir()
        cases = [(setup.repo, missing / ".." / "inside-run", True),
                 (setup.repo, missing / ".." / ".." / "outside-run", False),
                 (subdir, setup.repo / "sibling-run", True)]
        for platform, run, refused in cases:
            with self.subTest(platform=platform, run=run):
                with (patch.dict(os.environ, env, clear=True), contextlib.redirect_stderr(io.StringIO()),
                      contextlib.redirect_stdout(io.StringIO())):
                    result = main(["--hub-root", str(setup.hub), "--platform-repo", str(platform),
                                   "--run-dir", str(run), "--dry-run", "--journal-file", str(journal)])
                self.assertFalse(missing.exists())
                if refused:
                    self.assertEqual(result, 2)
                    self.assertFalse(Path(os.path.normpath(run)).exists())

    def test_dry_run_selects_committed_specs_while_daily_inspection_reads_local_edits(self):
        from automation.sync.inspect import inspect

        setup = self.published_fixture()
        setup.spec("edited-locally", [fixture.locator("source", "edited.ts", 2)])
        fixture.commit(setup.hub, "published atlas")
        setup.spec("edited-locally", [fixture.locator("source", "unchanged.ts")])
        journal = self.path / "empty.jsonl"
        journal.touch()
        run = self.path / "credit"
        summary = json.loads(self.invoke(run, ZERO_HOLDBACK, "--dry-run", "--journal-file", str(journal),
                                         hub=setup.hub, platform=setup.repo))
        self.assertEqual(summary["selected"], ["features/stable"])
        credit_impact = read_impact(run / "inspection")
        self.assertEqual({doc["doc_id"]: doc["decision"] for doc in credit_impact["documents"]},
                         {"features/edited-locally": "review", "features/stable": "unaffected"})

        daily_impact = inspect(setup.repo, fixture.REPOSITORY, setup.head, setup.hub,
                               self.path / "daily", BATCH.isoformat())
        self.assertEqual({doc["doc_id"]: doc["decision"] for doc in daily_impact["documents"]},
                         {"features/edited-locally": "unaffected", "features/stable": "unaffected"})

    def test_dry_run_uses_local_head_and_journal_and_applies_caps(self):
        setup = fixture.InspectTests()
        self.addCleanup(setup.doCleanups)
        setup.setUp()
        for name in ("alpha", "beta", "gamma"):
            setup.spec(name, [fixture.locator("src", "unchanged.ts")])
        setup.spec("hold", [fixture.locator("src", "edited.ts", 4)])
        for path in ("automation/policy/pricing.json", "apps/agent/prompts/audit-draft.md",
                     "apps/agent/prompts/audit-review.md"):
            target = setup.hub / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / path, target)
        fixture.git(setup.hub, "init", "-b", "main")
        hub_head = fixture.commit(setup.hub, "published atlas")
        journal = self.path / "journal.jsonl"
        journal.write_text(json.dumps({
            "job_id": "credit:alpha:draft", "job_kind": "credit_use", "doc_id": "features/alpha",
            "source_repository": fixture.REPOSITORY, "source_revision": setup.base, "batch_date": "2026-04-28",
            "recorded_at": "2026-04-28T12:00:00+09:00", "provider": "anthropic", "model": "fixture",
            "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "estimated_usd": 1,
            "result_hash": None, "sensitivity": "public", "outcome": "reserved",
        }) + "\n", encoding="utf-8")

        env = ZERO_HOLDBACK | {"DEV_SPEND_CAP_USD": "off"}
        for name, override, flags, allowed, reason, ids in (
            ("dry", {}, ["--dry-run"], True, None, ["features/beta", "features/gamma"]),
            ("enabled", {"SPARE_CREDIT_ENABLED": "true", "SPARE_MAX_DOCS_PER_RUN": "1"},
             [], True, None, ["features/beta"]),
            ("run_cap", {"SPARE_MAX_USD_PER_RUN": "1"}, ["--dry-run"],
             False, "run_cap", ["features/beta", "features/gamma"]),
            ("budget", {"MONTHLY_OPENAI_BUDGET_USD": "0"}, ["--dry-run"],
             False, "budget_exceeded", ["features/beta", "features/gamma"]),
        ):
            with self.subTest(run=name):
                run = self.path / name
                summary = json.loads(self.invoke(run, env | override, *flags, "--journal-file", str(journal),
                                                 hub=setup.hub, platform=setup.repo))
                self.assertEqual((summary["allowed"], summary["reason"], summary["selected"]), (allowed, reason, ids))
                self.assertEqual(set(summary["cost_usd"]), {"anthropic", "openai"})
                self.assertGreater(summary["cost_usd"]["anthropic"], 0)
                self.assertGreater(summary["cost_usd"]["openai"], 0)
                impact = read_impact(run)
                self.assertEqual((impact["head"], impact["base"]), (setup.base, setup.base))
                self.assertEqual([doc["doc_id"] for doc in impact["documents"]], ids)
                self.assertEqual(read_impact(run / "inspection")["head"], setup.head)
        self.assertEqual(fixture.git(setup.hub, "rev-parse", "HEAD"), hub_head)
        self.assertEqual(fixture.git(setup.hub, "status", "--porcelain"), "")
        self.assertEqual(fixture.git(setup.repo, "status", "--porcelain"), "")

    def test_remote_journal_fetch_leaves_hub_git_metadata_untouched(self):
        from automation.credit.__main__ import read_history
        from automation.sync.inputs import git

        remote = self.path / "remote"
        remote.mkdir()
        fixture.git(remote, "init", "-b", "sync-journal")
        fixture.write(remote, "journal/2026-04.jsonl", json.dumps({
            "job_id": "credit:sample:draft", "job_kind": "credit_use", "doc_id": "features/sample",
            "source_repository": fixture.REPOSITORY, "source_revision": "a" * 40, "batch_date": "2026-04-28",
            "provider": "anthropic", "model": "fixture", "input_tokens": 0, "output_tokens": 0,
            "cached_tokens": 0, "estimated_usd": 1, "result_hash": None, "sensitivity": "public",
            "outcome": "reserved",
        }) + "\n")
        tip = fixture.commit(remote, "usage journal")
        hub = self.path / "hub"
        pricing = hub / "automation/policy/pricing.json"
        pricing.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "automation/policy/pricing.json", pricing)
        fixture.git(hub, "init", "-b", "main")
        head = fixture.commit(hub, "pricing")
        fixture.git(hub, "remote", "add", "origin", "../remote")
        with patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": "file"}):
            self.assertEqual(list(read_history(hub, None)), ["credit:sample:draft"])
        self.assertFalse((hub / ".git/FETCH_HEAD").exists())
        self.assertNotEqual(git(hub, "cat-file", "-e", tip, check=False), 0)
        self.assertEqual(fixture.git(hub, "rev-parse", "HEAD"), head)


if __name__ == "__main__":
    unittest.main()
