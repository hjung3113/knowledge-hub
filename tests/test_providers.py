"""Exercise both pinned SDKs through HTTP fixtures and the sync pipeline."""

from contextlib import contextmanager, redirect_stdout
from importlib.util import find_spec
import io
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import test_sync as sync_fixture
import yaml
from automation.collectors.bundle import vc
from automation.providers.anthropic_client import draft_proposal
from automation.providers.openai_client import review_claims
from automation.providers.transport import Exchange, provider_client, replay_fixture
from automation.sync.artifacts import managed_path, write_json
from automation.sync.draft import draft, main as draft_main
from automation.sync.inspect import inspect
from automation.sync.journal import JOURNAL_REF, branch_entries, cycle_start, local_entries
from automation.sync.publish import Runner, persist_usage, publish


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/providers"
SYNTHETIC = {"ANTHROPIC_API_KEY": "fixture-only-anthropic", "OPENAI_API_KEY": "fixture-only-openai"}
SETTINGS = dict(SYNTHETIC, EXTERNAL_LLM_ENABLED="true")
HAS_SDKS = all(find_spec(name) is not None for name in ("anthropic", "openai", "httpx2"))


class Replay:
    def __init__(self, revision="d" * 40, **cases):
        self.revision, self.cases = revision, cases
        self.calls, self.requests = [], []
        self.sdk_retries = None

    @contextmanager
    def __call__(self, provider, key, keys, observation):
        self.calls.append(provider)
        name = self.cases.get(provider, "success")
        transport, complete = replay_fixture(FIXTURES / provider / f"{name}.json",
                                             substitutions={"__SOURCE_REVISION__": self.revision},
                                             requests=self.requests)
        with provider_client(provider, key, keys, observation, transport=transport) as client:
            yield client if self.sdk_retries is None else client.with_options(max_retries=self.sdk_retries)
        complete()


@unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
class SDKTests(unittest.TestCase):
    def test_provider_cases(self):
        fixtures = [
            ("success", None, 1), ("invalid", "validation_failed", 1), ("refusal", "provider_error", 1),
            ("truncated", "validation_failed", 1), ("rate-limit", None, 2),
            ("server-error", "provider_error", 3), ("timeout", "timeout", 3),
        ]
        for provider, adapter, model in (
            ("anthropic", draft_proposal, "claude-opus-5-5"), ("openai", review_claims, "gpt-6.2-sol"),
        ):
            for case, failure, count in fixtures:
                with self.subTest(provider=provider, case=case), patch.dict(os.environ, {}, clear=True):
                    replay = Replay(**{provider: case})
                    # These fixtures also document the SDK's retry behavior
                    # when callers opt in. The scheduled path does not retry.
                    replay.sdk_retries = 2
                    observation = Exchange()
                    with replay(provider, "fixture-only", ("fixture-only",), observation) as client:
                        result = adapter(client, model=model, system="fixture instructions", data="fixture evidence")
                    self.assertEqual(result.failure, failure)
                    self.assertEqual(result.model, model)
                    self.assertEqual(len(replay.requests), count)
                    if failure is None:
                        self.assertTrue(result.value)
                        self.assertGreater(result.usage[0].output_tokens, 0)
                    elif case in {"server-error", "timeout"}:
                        self.assertEqual(observation.uncertain_attempts, 3)

    def test_fallback_reports_answering_model_and_both_iterations(self):
        replay = Replay(anthropic="fallback")
        with patch.dict(os.environ, {}, clear=True), replay(
            "anthropic", "fixture-only", ("fixture-only",), Exchange()
        ) as client:
            result = draft_proposal(client, model="claude-opus-5-5", system="fixture", data="fixture")
        self.assertEqual(result.model, "claude-opus-4-8")
        self.assertEqual([item.model for item in result.usage], ["claude-opus-5-5", "claude-opus-4-8"])

    def test_scheduled_defaults_allow_ten_minutes_without_retrying_paid_requests(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path = Path(tmp) / "timeout.json"
            for provider, adapter, model, token_key in (
                ("anthropic", draft_proposal, "claude-opus-5-5", "max_tokens"),
                ("openai", review_claims, "gpt-6.2-sol", "max_output_tokens"),
            ):
                fixture = vc.read_json(FIXTURES / provider / "timeout.json")
                fixture["exchanges"] = fixture["exchanges"][:1]
                fixture["exchanges"][0]["request"]["body"][token_key] = 16_000
                write_json(path, fixture)
                transport, complete = replay_fixture(path)
                observation = Exchange()
                with provider_client(provider, "fixture-only", ("fixture-only",), observation,
                                     transport=transport) as client:
                    self.assertEqual(client.timeout.read, 600)
                    self.assertEqual(client.max_retries, 0)
                    result = adapter(client, model=model, system="fixture instructions", data="fixture evidence")
                self.assertEqual(result.failure, "timeout")
                self.assertEqual(observation.uncertain_attempts, 1)
                complete()

    def test_record_and_logs_exclude_headers_and_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for provider, adapter, model, fake_key in (
                ("anthropic", draft_proposal, "claude-opus-5-5", SYNTHETIC["ANTHROPIC_API_KEY"]),
                ("openai", review_claims, "gpt-6.2-sol", SYNTHETIC["OPENAI_API_KEY"]),
            ):
                fixture = json.loads((FIXTURES / provider / "server-error.json").read_text())
                fixture["exchanges"] = fixture["exchanges"][:1]
                for exchange in fixture["exchanges"]:
                    exchange["response"]["body"]["error"]["message"] = f"echoed {fake_key}"
                    exchange["response"]["body"]["error"]["Authorization"] = "fixture-header-only"
                    exchange["response"]["body"]["error"]["x-api-key"] = "fixture-header-only"
                source = directory / "incoming.json"
                write_json(source, fixture)
                transport, complete = replay_fixture(source)
                messages = io.StringIO()
                handler = logging.StreamHandler(messages)
                logger = logging.getLogger()
                level = logger.level
                logger.setLevel(logging.DEBUG)
                logger.addHandler(handler)
                try:
                    with patch.dict(os.environ, {"KH_PROVIDER_RECORD_DIR": tmp, "OPENAI_LOG": "debug",
                                                 "ANTHROPIC_LOG": "debug"}, clear=True):
                        with provider_client(provider, fake_key, (fake_key,), Exchange(), transport=transport) as client:
                            result = adapter(client, model=model, system="fixture", data=f'{{"headers": "{fake_key}"}}')
                finally:
                    logger.removeHandler(handler)
                    logger.setLevel(level)
                complete()
                self.assertEqual(result.failure, "provider_error")
                recording, = (directory / provider).glob("*.json")
                text = recording.read_text()
                self.assertFalse(json.loads(text)["synthetic"])
                for forbidden in (fake_key, "fixture-header-only", "Authorization", "x-api-key", '"headers"'):
                    self.assertNotIn(forbidden, text)
                    self.assertNotIn(forbidden, messages.getvalue())
                self.assertIn("[redacted]", text)


class FixtureRunner(Runner):
    def __init__(self, root, fail=False):
        super().__init__(root)
        self.fail = fail

    def gates(self):
        if self.fail:
            raise subprocess.CalledProcessError(1, ["fixture-gate"])
        return ["Fixture gate"]

    def gh(self, *args, **kwargs):
        raise AssertionError("fixture must not use GitHub")


def make_run(fixture, name="run"):
    fixture.spec("review", [
        sync_fixture.locator("edit", "edited.ts", 2),
        sync_fixture.locator("same", "unchanged.ts", 1),
        dict(ref="endpoint", kind="endpoint", endpoint_id="find"),
    ])
    for relative in ("automation/policy/pricing.json", "apps/agent/prompts/draft.md", "apps/agent/prompts/review.md"):
        target = fixture.hub / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    run = fixture.path / name
    inspect(fixture.repo, sync_fixture.REPOSITORY, fixture.head, fixture.hub, run, sync_fixture.BATCH)
    return run


@unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
class DraftTests(unittest.TestCase):
    def setUp(self):
        self.fixture = sync_fixture.InspectTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.run = make_run(self.fixture)
        self.hub = self.fixture.hub
        sync_fixture.git(self.hub, "init", "-b", "main")
        self.replay = Replay(self.fixture.head)

    def run_draft(self, *, settings=None, run=None, root=None):
        with patch.dict(os.environ, dict(SETTINGS if settings is None else settings), clear=True):
            return draft(run or self.run, root or self.hub, client_factory=self.replay)

    def checkout(self):
        git = sync_fixture.git
        remote = self.fixture.path / "hub.git"
        git(self.fixture.path, "init", "--bare", "-b", "main", str(remote))
        sync_fixture.commit(self.hub, "fixture Hub baseline")
        git(self.hub, "remote", "add", "origin", str(remote))
        git(self.hub, "push", "-u", "origin", "main")
        git(self.hub, "switch", "--detach")
        return remote

    def test_full_run_publish_dry_run_and_local_reuse(self):
        result = self.run_draft()
        self.assertEqual(result["documents"]["features/review"], {"draft":"succeeded", "review":"succeeded"})
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        payload = json.loads(self.replay.requests[0]["body"]["messages"][0]["content"])
        self.assertEqual(payload["untrusted_changed_sources"][0]["base"]["text"], "edit me\n")
        self.assertEqual(payload["untrusted_changed_sources"][0]["head"]["text"], "new version\n")
        self.assertEqual(payload["unchanged_locators"], [{"ref":"same", "locator":"unchanged.ts#L1"}])
        self.assertNotIn("untrusted_proposal", payload)
        self.assertEqual(self.run_draft(), result)
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        remote = self.checkout()
        with redirect_stdout(io.StringIO()) as output:
            publish(self.run, self.hub, dry_run=True, runner=FixtureRunner(self.hub))
        self.assertIn("estimated USD 0.00674000", output.getvalue())
        self.assertIn("estimated USD 0.00343000", output.getvalue())
        self.assertIn("운영 환경에 배포된 버전", output.getvalue())
        self.assertEqual(sync_fixture.git(remote, "branch", "--list"), "* main")
        page, = (self.hub / "apps/docs/content/docs/decisions-operations/sync-log").glob("*.mdx")
        rendered = page.read_text()
        self.assertIn('<EvidenceStatus status="unknown" />', rendered)
        self.assertNotIn('<EvidenceStatus status="verified" />', rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("근거 검토 모델", rendered)

    def test_budget_and_source_denied_make_no_call(self):
        result = self.run_draft(settings=dict(SETTINGS, DEV_SPEND_CAP_USD="0"))
        self.assertEqual(result["reason"], "budget_exceeded")
        self.assertEqual(self.replay.calls, [])
        budget_record = json.loads((self.run / "draft/journal.jsonl").read_text())
        self.assertEqual(budget_record["failure_reason_code"], "budget_exceeded")
        denied = make_run(self.fixture, "denied")
        write_json(self.hub / sync_fixture.POLICY, {
            "default_classification": "unknown", "repositories": {sync_fixture.REPOSITORY: "internal_only"},
        })
        result = self.run_draft(run=denied)
        self.assertEqual(result["reason"], "source_denied")
        self.assertEqual(self.replay.calls, [])
        denied_record = json.loads((denied / "draft/journal.jsonl").read_text())
        self.assertEqual(denied_record["failure_reason_code"], "source_denied")

    def test_unknown_model_and_review_budget_make_no_provider_call_for_that_stage(self):
        result = self.run_draft(settings=dict(SETTINGS, ANTHROPIC_MODEL="unknown-model"))
        self.assertEqual(result["reason"], "no_price")
        self.assertEqual(self.replay.calls, [])
        refused = make_run(self.fixture, "review-budget")
        result = self.run_draft(run=refused, settings=dict(SETTINGS, MONTHLY_OPENAI_BUDGET_USD="0"))
        self.assertEqual(result["documents"]["features/review"]["review"], "budget_exceeded")
        self.assertEqual(self.replay.calls, ["anthropic"])

    def test_changes_to_cited_bytes_fail_closed(self):
        path = self.run / "excerpts/features-review.json"
        data = vc.read_json(path)
        data[0]["head"] = "uninspected text"
        write_json(path, data)
        result = self.run_draft()
        self.assertEqual(result["reason"], "source_unavailable")
        self.assertEqual(self.replay.calls, [])

    def test_missing_review_key_publishes_unreviewed_model_claims(self):
        result = self.run_draft(settings={"EXTERNAL_LLM_ENABLED":"true", "ANTHROPIC_API_KEY":SYNTHETIC["ANTHROPIC_API_KEY"]})
        self.assertEqual(result["documents"]["features/review"]["review"], "openai_key_missing")
        self.assertEqual(self.replay.calls, ["anthropic"])
        self.checkout()
        with redirect_stdout(io.StringIO()):
            publish(self.run, self.hub, dry_run=True, runner=FixtureRunner(self.hub))
        page, = (self.hub / "apps/docs/content/docs/decisions-operations/sync-log").glob("*.mdx")
        content = page.read_text()
        self.assertIn("독립 검토 없음", content)
        self.assertEqual(content.count("독립 검토를 거치지 않은 주장입니다."), 2)

    def test_missing_draft_key_prints_one_line(self):
        with patch.dict(os.environ, {"EXTERNAL_LLM_ENABLED":"true"}, clear=True), patch(
            "sys.argv", ["draft", "--run-dir", str(self.run), "--hub-root", str(self.hub)]
        ), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(draft_main(), 0)
        self.assertEqual(output.getvalue(), "draft: skipped — ANTHROPIC_API_KEY is not set\n")
        self.assertEqual(vc.read_json(self.run / "draft/status.json")["reason"], "anthropic_key_missing")

    def test_journal_survives_gate_failure_and_appends_only_once(self):
        self.run_draft()
        remote = self.checkout()
        with self.assertRaises(subprocess.CalledProcessError):
            publish(self.run, self.hub, runner=FixtureRunner(self.hub, fail=True))
        git = sync_fixture.git
        tip = git(remote, "rev-parse", "refs/heads/sync-journal")
        self.assertEqual(git(remote, "rev-list", "--count", tip), "1")
        journal, = branch_entries(self.hub, JOURNAL_REF).values()
        self.assertEqual(len(journal[1]), 2)
        persist_usage(self.run, FixtureRunner(self.hub))
        self.assertEqual(git(remote, "rev-parse", "refs/heads/sync-journal"), tip)
        self.assertEqual(git(remote, "branch", "--list", "docs-sync/*"), "")

    def test_reuse_on_fresh_checkout_from_committed_batch(self):
        self.run_draft()
        next_run = make_run(self.fixture, "next-run")
        remote = self.checkout()
        with patch("automation.sync.publish.update_pr"):
            publish(self.run, self.hub, runner=FixtureRunner(self.hub))
        checkout = self.fixture.path / "fresh-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(checkout))
        result = self.run_draft(run=next_run, root=checkout)
        self.assertEqual(result["documents"]["features/review"], {"draft": "succeeded", "review": "succeeded"})
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        self.assertFalse((next_run / "draft/journal.jsonl").exists())

    def test_next_day_reuses_proposal_from_an_unmerged_batch(self):
        self.run_draft()
        tomorrow = self.fixture.path / "tomorrow"
        inspect(self.fixture.repo, sync_fixture.REPOSITORY, self.fixture.head, self.hub,
                tomorrow, "2026-11-26")
        self.assertEqual(vc.read_json(tomorrow / "impact.json")["input_hash"],
                         vc.read_json(self.run / "impact.json")["input_hash"])
        remote = self.checkout()
        # Simulate an existing journal from before result files were persisted.
        with patch("automation.sync.publish.update_pr"), patch("automation.sync.publish.journal_results",
                                                              return_value={}):
            publish(self.run, self.hub, runner=FixtureRunner(self.hub))
        fresh = self.fixture.path / "tomorrow-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(fresh))
        result = self.run_draft(run=tomorrow, root=fresh)
        self.assertEqual(result["documents"]["features/review"], {"draft": "succeeded", "review": "succeeded"})
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        self.assertEqual((tomorrow / "draft/features-review/proposal.json").read_bytes(),
                         (self.run / "draft/features-review/proposal.json").read_bytes())

    def test_paid_results_survive_publish_gate_failure(self):
        self.run_draft()
        next_run = make_run(self.fixture, "retry-after-gates")
        remote = self.checkout()
        with self.assertRaises(subprocess.CalledProcessError):
            publish(self.run, self.hub, runner=FixtureRunner(self.hub, fail=True))
        fresh = self.fixture.path / "gate-retry-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(fresh))
        result = self.run_draft(run=next_run, root=fresh)
        self.assertEqual(result["documents"]["features/review"], {"draft": "succeeded", "review": "succeeded"})
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        paths = sync_fixture.git(remote, "ls-tree", "-r", "--name-only", "refs/heads/sync-journal").splitlines()
        results = [Path(path) for path in paths if path.startswith("journal/results/")]
        self.assertEqual(len(results), 2)
        self.assertTrue(all(managed_path(path) for path in results))
        self.assertFalse(managed_path(Path("journal/results/unmanaged.json")))
        sync_fixture.git(fresh, "switch", "--detach")
        with redirect_stdout(io.StringIO()) as output:
            publish(next_run, fresh, dry_run=True, runner=FixtureRunner(fresh))
        self.assertIn("운영 환경에 배포된 버전", output.getvalue())

    def test_unexpected_review_response_keeps_the_reserved_cost(self):
        fixtures = self.fixture.path / "unexpected-response"
        shutil.copytree(FIXTURES, fixtures)
        path = fixtures / "openai/success.json"
        value = vc.read_json(path)
        value["exchanges"][-1]["response"]["body"]["usage"]["input_tokens_details"] = None
        write_json(path, value)
        with patch(f"{__name__}.FIXTURES", fixtures):
            result = self.run_draft()
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        self.assertEqual(result["documents"]["features/review"], {"draft": "succeeded", "review": "validation_failed"})
        entries = local_entries(self.run / "draft/journal.jsonl")
        review, = (entry for entry in entries.values() if entry["provider"] == "openai")
        self.assertEqual(review["outcome"], "reserved")
        self.assertGreater(review["estimated_usd"], 0.16)

    def test_interrupt_after_sdk_call_retains_reservation_and_blocks_repeat(self):
        @contextmanager
        def interrupt(*args):
            with self.replay(*args) as client:
                yield client
            raise KeyboardInterrupt

        with patch.dict(os.environ, SETTINGS, clear=True), self.assertRaises(KeyboardInterrupt):
            draft(self.run, self.hub, client_factory=interrupt)
        path = self.run / "draft/journal.jsonl"
        entry, = local_entries(path).values()
        self.assertEqual(entry["outcome"], "reserved")
        self.assertGreater(entry["estimated_usd"], 0)
        # With a fresh run directory, only the published reservation prevents the repeat.
        next_run = make_run(self.fixture, "retry-after-interrupt")
        remote = self.checkout()
        persist_usage(self.run, FixtureRunner(self.hub))
        fresh = self.fixture.path / "interrupt-retry-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(fresh))
        self.assertEqual(self.run_draft(run=next_run, root=fresh)["reason"], "already_attempted")
        self.assertEqual(self.replay.calls, ["anthropic"])

    def test_journal_push_rejection_stops_before_publication_gates(self):
        class RejectJournalPush(FixtureRunner):
            def git(self, *args, **kwargs):
                if args[0] == "push":
                    self.assert_journal_ref(args[-1])
                    return subprocess.CompletedProcess(args, 1, "", "rejected")
                return super().git(*args, **kwargs)

            @staticmethod
            def assert_journal_ref(refspec):
                if not refspec.endswith(":refs/heads/sync-journal"):
                    raise AssertionError("attempted docs push after journal rejection")

            def gates(self):
                raise AssertionError("attempted publication gates after journal rejection")

        self.run_draft()
        remote = self.checkout()
        with self.assertRaisesRegex(ValueError, "usage journal push failed"):
            publish(self.run, self.hub, runner=RejectJournalPush(self.hub))
        self.assertEqual(sync_fixture.git(remote, "branch", "--list", "docs-sync/*"), "")

    def test_failed_draft_without_status_renders_failure(self):
        self.checkout()
        with patch.dict(os.environ, {"HUB_DRAFT_RESULT": "failure"}, clear=True), redirect_stdout(io.StringIO()):
            publish(self.run, self.hub, dry_run=True, runner=FixtureRunner(self.hub))
        page, = (self.hub / "apps/docs/content/docs/decisions-operations/sync-log").glob("*.mdx")
        self.assertIn("모델 초안 작업 실패", page.read_text(encoding="utf-8"))

    def test_tampered_review_fails_but_spend_is_persisted(self):
        self.run_draft()
        remote = self.checkout()
        path = self.run / "draft/features-review/verdicts.json"
        verdicts = vc.read_json(path)
        verdicts[1]["claim_index"] = 0
        write_json(path, verdicts)
        with self.assertRaisesRegex(ValueError, "verdicts do not match the usage journal"):
            publish(self.run, self.hub, runner=FixtureRunner(self.hub))
        self.assertTrue(sync_fixture.git(remote, "rev-parse", "refs/heads/sync-journal"))
        self.assertEqual(sync_fixture.git(remote, "branch", "--list", "docs-sync/*"), "")


class CycleTests(unittest.TestCase):
    def test_cycle_clamps_missing_day_and_spans_year(self):
        from datetime import date
        self.assertEqual(cycle_start(date(2026, 3, 1), 31), date(2026, 2, 28))
        self.assertEqual(cycle_start(date(2026, 1, 1), 15), date(2025, 12, 15))

    def test_draft_workflow_keeps_time_and_artifact_handoff_bounded(self):
        jobs = yaml.safe_load((ROOT / ".github/workflows/docs-sync.yml").read_text())["jobs"]
        draft_job, publish_job = jobs["draft"], jobs["publish"]
        draft_step = next(step for step in draft_job["steps"] if "automation.sync.draft" in step.get("run", ""))
        persist_step = next(step for step in publish_job["steps"] if "--journal-only" in step.get("run", ""))
        self.assertFalse(draft_job["steps"][0]["with"]["persist-credentials"])
        self.assertGreater(draft_job["timeout-minutes"], draft_step["timeout-minutes"])
        self.assertGreater(draft_step["timeout-minutes"], 60)
        self.assertIn("always()", publish_job["if"])
        self.assertIn("artifact_id", persist_step["if"])
        self.assertIn("GH_TOKEN", persist_step["env"])
        for step in publish_job["steps"][:publish_job["steps"].index(persist_step)]:
            self.assertNotEqual(step.get("with", {}).get("name"), "docs-sync")
            self.assertNotIn("setup-node", step.get("uses", ""))
