"""Exercise both pinned SDKs through HTTP fixtures and the sync pipeline."""

from contextlib import contextmanager, redirect_stderr, redirect_stdout
from decimal import Decimal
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
from automation.sync.artifacts import input_hash, managed_path, write_json
from automation.sync.draft import call_estimate, checked_payload, draft, main as draft_main
from automation.sync.evidence import bundles_in, canonical_json, digest, manifest_digest, read_impact
from automation.providers import Usage
from automation.sync.journal import (
    Budget, amount, read_prices, usage_cost, branch_entries, cycle_start, journal_history, local_entries, now, remote_journal_tip,
)
from automation.sync.publish import persist_usage, publish
from automation.sync.publish_journal import append_to_branch, write_commit
from automation.sync.reserve import main as reserve_main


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

    def test_live_captures_replay_with_every_billed_token_class(self):
        # Reviewed, minimized captures from manual run 46566750261 (2026-12-01).
        prices = read_prices(ROOT)
        for provider, adapter, model, expected, cost in (
            ("anthropic", draft_proposal, "claude-opus-5-5",
             Usage("claude-opus-5-5", 26601, 1949, cached_tokens=1110),
             "0.145606"),  # equals the run journal's estimate
            # input_tokens 29404 includes 29401 cache-write tokens billed at 1.25x input.
            ("openai", review_claims, "gpt-6.2-sol",
             Usage("gpt-6.2-sol", 3, 808, cache_write_tokens=29401),
             "0.0815885"),  # the journal recorded 0.066888 before the fix
        ):
            with self.subTest(provider=provider), patch.dict(os.environ, {}, clear=True):
                fixture = json.loads((FIXTURES / provider / "live-success.json").read_text(encoding="utf-8"))
                self.assertFalse(fixture["synthetic"])
                replay = Replay(**{provider: "live-success"})
                with replay(provider, "fixture-only", ("fixture-only",), Exchange()) as client:
                    result = adapter(client, model=model, system="fixture instructions", data="fixture evidence")
                self.assertIsNone(result.failure)
                self.assertTrue(result.value)
                self.assertEqual(result.usage, (expected,))
                self.assertEqual(usage_cost(prices, provider, result.usage[0]), Decimal(cost))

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


def make_run(fixture, name="run"):
    fixture.spec("review", [
        sync_fixture.locator("edit", "edited.ts", 2),
        sync_fixture.locator("same", "unchanged.ts", 1),
        dict(ref="endpoint", kind="endpoint", endpoint_id="find"),
        dict(ref="story", kind="storybook", story_id="test--default"),
    ])
    for relative in ("automation/policy/pricing.json", "apps/agent/prompts/draft.md", "apps/agent/prompts/review.md"):
        target = fixture.hub / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    run = fixture.path / name
    sync_fixture.inspect(fixture.repo, sync_fixture.REPOSITORY, fixture.head, fixture.hub, run, sync_fixture.BATCH)
    return run


@unittest.skipUnless(HAS_SDKS, "provider SDKs unavailable; install requirements-providers.txt --require-hashes")
class DraftTests(unittest.TestCase):
    def setUp(self):
        self.fixture = sync_fixture.InspectTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.run = make_run(self.fixture)
        self.hub = self.fixture.hub
        self.path = self.fixture.path
        sync_fixture.git(self.hub, "init", "-b", "main")
        self.replay = Replay(self.fixture.head)
        self.checkout()
        self.trusted = manifest_digest(vc.read_json(self.run / "impact.json"))

    def settings(self, run, settings, attempt):
        trusted = self.trusted if run == self.run else manifest_digest(vc.read_json(run / "impact.json"))
        return {"GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": str(attempt), "SYNC_INSPECT_DIGEST": trusted,
                **(SETTINGS if settings is None else settings)}

    def reserve_run(self, run, settings, *, expected_exit=0):
        env = {name: value for name, value in settings.items() if name not in SYNTHETIC}
        env.update({f"SYNC_{provider}_KEY_PRESENT": "true" if settings.get(f"{provider}_API_KEY") else "false"
                    for provider in ("ANTHROPIC", "OPENAI")})
        with tempfile.TemporaryDirectory(dir=self.path) as work:
            root = Path(work) / "reserve"
            sync_fixture.git(self.path, "clone", str(self.remote), str(root))
            with patch.dict(os.environ, env, clear=True), patch(
                "sys.argv", ["reserve", "--run-dir", str(run), "--hub-root", str(root),
                             "--platform-repo", str(self.fixture.repo)],
            ):
                self.assertEqual(reserve_main(), expected_exit)

    def run_draft(self, *, settings=None, run=None, root=None, attempt=1, prepare=True, platform=None, replay=None):
        run = run or self.run
        settings = self.settings(run, settings, attempt)
        if prepare:
            self.reserve_run(run, settings)
        with patch.dict(os.environ, settings, clear=True):
            return draft(run, root or self.hub, platform=platform, client_factory=replay or self.replay)

    def checkout(self):
        if hasattr(self, "remote"):
            return self.remote
        git = sync_fixture.git
        remote = self.remote = self.fixture.path / "hub.git"
        git(self.fixture.path, "init", "--bare", "-b", "main", str(remote))
        sync_fixture.commit(self.hub, "fixture Hub baseline")
        git(self.hub, "remote", "add", "origin", str(remote))
        git(self.hub, "push", "-u", "origin", "main")
        git(self.hub, "switch", "--detach")
        sync_fixture.install_fake_github(self)
        return remote

    def publish_run(self, *, run=None, root=None, fail=False, **kwargs):
        root = root or self.hub
        runner = kwargs.pop("runner", sync_fixture.FakeGitHubRunner(root, self.gh, fail_gate=fail))
        publish(run or self.run, root, platform=self.fixture.repo, runner=runner, **kwargs)

    def remote_history(self, root=None):
        tip = sync_fixture.git(self.remote, "rev-parse", "refs/heads/sync-journal")
        return journal_history(root or self.hub, tip)

    def assert_charged(self, fresh, providers):
        history = self.remote_history(fresh)
        self.assertEqual({entry["provider"] for entry in history.values()}, set(providers))
        self.assertTrue(all(entry["outcome"] == "reserved" for entry in history.values()))
        total = sum(amount(entry["estimated_usd"]) for entry in history.values())
        with patch.dict(os.environ, {"DEV_SPEND_CAP_USD": str(total)}, clear=True):
            budget = Budget(fresh, history)
            self.assertFalse(budget.allows(providers[0], amount("0.000001"), now().date()))
        for entry in history.values():
            provider = entry["provider"]
            monthly = f"MONTHLY_{provider.upper()}_BUDGET_USD"
            with patch.dict(os.environ, {"DEV_SPEND_CAP_USD": "off", monthly: str(entry["estimated_usd"])}, clear=True):
                self.assertFalse(Budget(fresh, history).allows(provider, amount("0.000001"), now().date()))

    def usage_handoff(self, provider):
        path = self.run / "draft/journal.jsonl"
        entries = list(local_entries(path).values())
        entry, = (item for item in entries if item["provider"] == provider)
        runner = sync_fixture.FakeGitHubRunner(self.hub, self.gh)
        return path, entries, entry, runner

    def review_usage(self, *, cached):
        fixtures = self.path / "review-usage"
        shutil.copytree(FIXTURES, fixtures)
        path = fixtures / "openai/success.json"
        data = vc.read_json(path)
        usage = data["exchanges"][-1]["response"]["body"]["usage"]
        usage.update(output_tokens=100, total_tokens=1100)
        usage["input_tokens_details"]["cached_tokens"] = cached
        write_json(path, data)
        with patch(f"{__name__}.FIXTURES", fixtures):
            self.run_draft()

    def assert_settlement_rejected(self, path, entries, runner):
        refs = sync_fixture.git(self.remote, "show-ref")
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "journal entry does not match a durable reservation"):
            persist_usage(self.run, runner)
        self.assertEqual(sync_fixture.git(self.remote, "show-ref"), refs)
        self.assert_charged(self.hub, ["anthropic", "openai"])

    def test_full_run_publish_dry_run_and_local_reuse(self):
        result = self.run_draft()
        self.assertEqual(result["documents"]["features/review"], {"draft":"succeeded", "review":"succeeded"})
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        payload = json.loads(self.replay.requests[0]["body"]["messages"][0]["content"])
        self.assertEqual(payload["untrusted_changed_sources"][0]["base"]["text"], "edit me\n")
        self.assertEqual(payload["untrusted_changed_sources"][0]["head"]["text"], "new version\n")
        story = vc.read_json(self.run / "base" / sync_fixture.SNAPSHOTS / "storybook-index.json")
        self.assertEqual(payload["unchanged_locators"], [
            {"ref": "same", "locator": "unchanged.ts#L1"},
            {"ref": "story", "locator": story["snapshot"]["locator"]},
        ])
        self.assertNotIn("untrusted_proposal", payload)
        self.assertEqual(self.run_draft(), result)
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        remote = self.checkout()
        journal_tip = sync_fixture.git(remote, "rev-parse", "refs/heads/sync-journal")
        with redirect_stdout(io.StringIO()) as output:
            self.publish_run(dry_run=True)
        self.assertIn("estimated USD 0.00674000", output.getvalue())
        self.assertIn("estimated USD 0.00343000", output.getvalue())
        self.assertIn("운영 환경에 배포된 버전", output.getvalue())
        self.assertEqual(sync_fixture.git(remote, "branch", "--list", "docs-sync/*"), "")
        self.assertEqual(sync_fixture.git(remote, "rev-parse", "refs/heads/sync-journal"), journal_tip)
        self.assertEqual(vc.read_json(self.state)["calls"], [])
        self.assertFalse((self.hub / "apps/docs/content/docs/decisions-operations/sync-log").exists())
        self.publish_run()
        page, = (self.hub / "apps/docs/content/docs/decisions-operations/sync-log").glob("*.mdx")
        rendered = page.read_text()
        self.assertIn('<EvidenceStatus status="unknown" />', rendered)
        self.assertNotIn('<EvidenceStatus status="verified" />', rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn("근거 검토 모델", rendered)
        overview, disclosure, details = rendered.partition("<details>\n")
        self.assertIn("## 동기화 요약", overview)
        self.assertEqual(disclosure, "<details>\n")
        self.assertNotIn("검토 의견", overview)
        self.assertIn("검토 의견", details)
        self.assertTrue(details.endswith("</details>\n"))

    def test_budget_and_source_denied_make_no_call(self):
        result = self.run_draft(settings=dict(SETTINGS, DEV_SPEND_CAP_USD="0"))
        self.assertEqual(result["reason"], "budget_exceeded")
        self.assertEqual(self.replay.calls, [])
        self.assertFalse((self.run / "draft/journal.jsonl").exists())
        denied = make_run(self.fixture, "denied")
        write_json(self.hub / sync_fixture.POLICY, {
            "default_classification": "unknown", "repositories": {sync_fixture.REPOSITORY: "internal_only"},
        })
        sync_fixture.commit(self.hub, "fixture policy denies model input")
        sync_fixture.git(self.hub, "push", "origin", "HEAD:refs/heads/main")
        result = self.run_draft(run=denied)
        self.assertEqual(result["reason"], "source_denied")
        self.assertEqual(self.replay.calls, [])
        self.assertFalse((denied / "draft/journal.jsonl").exists())
        self.assertEqual(sync_fixture.git(self.remote, "branch", "--list", "sync-journal"), "")

    def test_stage_the_reserve_step_could_not_afford_reports_budget_exceeded(self):
        # Settled calls cost less than their reservations; the reason must still name the budget.
        impact = read_impact(self.run)
        doc = next(item for item in impact["documents"] if item["doc_id"] == "features/review")
        payload, _ = checked_payload(self.run, self.hub, impact, self.trusted, doc, bundles_in(self.run, impact)[doc["doc_id"]])
        data = canonical_json(payload)
        with patch.dict(os.environ, SETTINGS, clear=True):
            prices = Budget(self.hub, {})
            draft_cost = call_estimate(self.hub, prices, "draft", data)[2]
            review_cost = call_estimate(self.hub, prices, "review", data, review_upper_bound=True)[2]
        cap = draft_cost + review_cost / 2
        result = self.run_draft(settings=dict(SETTINGS, DEV_SPEND_CAP_USD=str(cap)))
        self.assertEqual(self.replay.calls, ["anthropic"])
        settled = sum(amount(entry["estimated_usd"]) for entry in local_entries(self.run / "draft/journal.jsonl").values())
        self.assertLessEqual(settled + review_cost, cap)
        self.assertEqual(result["documents"]["features/review"]["review"], "budget_exceeded")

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

    def forge_cited_bytes_and_hash(self):
        path = self.run / "excerpts/features-review.json"
        excerpts = vc.read_json(path)
        excerpts[0]["head"] = "uninspected text"
        write_json(path, excerpts)
        impact_path = self.run / "impact.json"
        impact = vc.read_json(impact_path)
        bundle_path = self.run / "tree/atlas/bundles/review.json"
        bundle = vc.read_json(bundle_path)
        forged_hash = digest(excerpts[0]["head"])
        bundle["sources"][0]["content_hash"] = forged_hash
        impact["documents"][0]["sources"][0]["new"]["content_hash"] = forged_hash
        impact["input_hash"] = input_hash(impact)
        write_json(impact_path, impact)
        write_json(bundle_path, bundle)

    def test_coordinated_excerpt_and_metadata_tamper_fails_closed(self):
        self.reserve_run(self.run, self.settings(self.run, None, 1))
        self.forge_cited_bytes_and_hash()
        for expected, platform in ((self.trusted, None), ("", self.fixture.repo), ("", None)):
            with self.subTest(independent_output=bool(expected), pinned_checkout=platform is not None):
                result = self.run_draft(settings=dict(SETTINGS, SYNC_INSPECT_DIGEST=expected),
                                        prepare=False, platform=platform)
                self.assertEqual(self.replay.calls, [])
                self.assertEqual(result["reason"], "source_unavailable")

    def test_review_rechecks_evidence_after_draft_request(self):
        @contextmanager
        def tamper(*args):
            with self.replay(*args) as client:
                yield client
            if args[0] == "anthropic":
                self.forge_cited_bytes_and_hash()

        result = self.run_draft(replay=tamper)
        self.assertEqual(self.replay.calls, ["anthropic"])
        self.assertEqual(result["documents"]["features/review"]["review"], "source_unavailable")

    def test_unconfirmed_remote_reservation_prevents_request(self):
        settings = self.settings(self.run, None, 1)
        with self.subTest(stage="reservation push"):
            hook = sync_fixture.write(self.remote, "hooks/pre-receive", "#!/bin/sh\nexit 1\n")
            hook.chmod(0o755)
            try:
                with redirect_stderr(io.StringIO()) as output:
                    self.reserve_run(self.run, settings, expected_exit=2)
                self.assertIn("could not validate or push remote usage reservations", output.getvalue())
            finally:
                hook.unlink()
            fresh = self.path / "rejected-reservation"
            sync_fixture.git(self.path, "clone", str(self.remote), str(fresh))
            run = make_run(self.fixture, "rejected-reservation-run")
            self.assertEqual(self.run_draft(run=run, root=fresh, prepare=False)["reason"],
                             "reservation_unconfirmed")
            self.assertEqual(self.replay.calls, [])
        self.reserve_run(self.run, settings)
        for stage, reads, calls in (("draft", 1, []), ("review", 2, ["anthropic"])):
            with self.subTest(stage=stage):
                fresh = self.path / f"unconfirmed-checkout-{stage}"
                sync_fixture.git(self.path, "clone", str(self.remote), str(fresh))
                run = make_run(self.fixture, f"unconfirmed-run-{stage}")
                with patch("automation.sync.draft.remote_journal_tip",
                           side_effect=[remote_journal_tip(fresh)] * reads + [None]):
                    result = self.run_draft(run=run, root=fresh, prepare=False)
                self.assertEqual(self.replay.calls, calls)
                self.assertEqual(result["documents"]["features/review"][stage], "reservation_unconfirmed")

    def test_missing_review_key_publishes_unreviewed_model_claims(self):
        result = self.run_draft(settings={"EXTERNAL_LLM_ENABLED":"true", "ANTHROPIC_API_KEY":SYNTHETIC["ANTHROPIC_API_KEY"]})
        self.assertEqual(result["documents"]["features/review"]["review"], "openai_key_missing")
        self.assertEqual(self.replay.calls, ["anthropic"])
        self.checkout()
        with redirect_stdout(io.StringIO()):
            self.publish_run()
        page, = (self.hub / "apps/docs/content/docs/decisions-operations/sync-log").glob("*.mdx")
        content = page.read_text()
        self.assertIn("독립 검토 없음", content)
        self.assertEqual(content.count("독립 검토를 거치지 않은 주장입니다."), 2)

    def test_missing_draft_key_prints_one_line(self):
        settings = self.settings(self.run, {"EXTERNAL_LLM_ENABLED": "true"}, 1)
        self.reserve_run(self.run, settings)
        fresh = self.path / "missing-key-checkout"
        sync_fixture.git(self.path, "clone", str(self.remote), str(fresh))
        with patch.dict(os.environ, settings, clear=True), patch(
            "sys.argv", ["draft", "--run-dir", str(self.run), "--hub-root", str(fresh)]
        ), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(draft_main(), 0)
        self.assertEqual(output.getvalue(), "draft: skipped — ANTHROPIC_API_KEY is not set\n")
        self.assertEqual(vc.read_json(self.run / "draft/status.json")["reason"], "anthropic_key_missing")
        self.assertEqual(sync_fixture.git(self.remote, "branch", "--list", "sync-journal"), "")
        next_run = make_run(self.fixture, "key-restored")
        restored = self.path / "key-restored-checkout"
        sync_fixture.git(self.path, "clone", str(self.remote), str(restored))
        self.run_draft(run=next_run, root=restored, attempt=2, settings=dict(SETTINGS, SYNC_INSPECT_DIGEST=""),
                       platform=self.fixture.repo)
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])

    def test_journal_survives_gate_failure_and_appends_only_once(self):
        self.run_draft()
        remote = self.checkout()
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish_run(fail=True)
        git = sync_fixture.git
        tip = git(remote, "rev-parse", "refs/heads/sync-journal")
        self.assertEqual(git(remote, "rev-list", "--count", tip), "2")
        journal, = branch_entries(self.hub, commit=tip).values()
        self.assertEqual([json.loads(line)["outcome"] for line in journal[0].splitlines()],
                         ["reserved", "reserved", "succeeded", "succeeded"])
        self.assertEqual(len(journal[1]), 2)
        persist_usage(self.run, sync_fixture.FakeGitHubRunner(self.hub, self.gh))
        self.assertEqual(git(remote, "rev-parse", "refs/heads/sync-journal"), tip)
        self.assertEqual(git(remote, "branch", "--list", "docs-sync/*"), "")

    def test_reuse_on_fresh_checkout_from_committed_batch(self):
        self.run_draft()
        next_run = make_run(self.fixture, "next-run")
        remote = self.checkout()
        self.publish_run()
        checkout = self.fixture.path / "fresh-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(checkout))
        result = self.run_draft(run=next_run, root=checkout)
        self.assertEqual(result["documents"]["features/review"], {"draft": "succeeded", "review": "succeeded"})
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        self.assertFalse((next_run / "draft/journal.jsonl").exists())

    def test_next_day_reuses_proposal_from_an_unmerged_batch(self):
        self.run_draft()
        tomorrow = self.fixture.path / "tomorrow"
        sync_fixture.inspect(self.fixture.repo, sync_fixture.REPOSITORY, self.fixture.head, self.hub,
                tomorrow, "2026-11-26")
        self.assertEqual(vc.read_json(tomorrow / "impact.json")["input_hash"],
                         vc.read_json(self.run / "impact.json")["input_hash"])
        remote = self.checkout()
        # Simulate an existing journal from before result files were persisted.
        with patch("automation.sync.publish.journal_results", return_value={}):
            self.publish_run()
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
            self.publish_run(fail=True)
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
            self.publish_run(run=next_run, root=fresh, dry_run=True)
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
        reserved = self.remote_history()[review["job_id"]]
        self.assertEqual(review["outcome"], "failed")
        self.assertEqual(review["estimated_usd"], reserved["estimated_usd"])
        self.assertGreater(review["estimated_usd"], 0.16)

    def test_interrupt_after_sdk_call_retains_reservation_and_blocks_repeat(self):
        remote = self.checkout()

        @contextmanager
        def interrupt(*args):
            with self.replay(*args) as client:
                yield client
            if args[0] == "openai":
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.run_draft(replay=interrupt)
        path = self.run / "draft/journal.jsonl"
        entry, = (entry for entry in local_entries(path).values() if entry["provider"] == "openai")
        self.assertEqual(entry["outcome"], "reserved")
        self.assertGreater(entry["estimated_usd"], 0)
        # With a fresh run directory, only the published reservation prevents the repeat.
        next_run = make_run(self.fixture, "retry-after-interrupt")
        fresh = self.fixture.path / "interrupt-retry-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(fresh))
        self.assertEqual(self.run_draft(run=next_run, root=fresh, attempt=2)["reason"], "already_attempted")
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        self.assert_charged(fresh, ["anthropic", "openai"])

    def test_journal_push_rejection_stops_before_publication_gates(self):
        class RejectJournalPush(sync_fixture.FakeGitHubRunner):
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
        tip = sync_fixture.git(remote, "rev-parse", "refs/heads/sync-journal")
        with self.assertRaisesRegex(ValueError, "usage journal push failed"):
            self.publish_run(runner=RejectJournalPush(self.hub, self.gh))
        self.assertEqual(sync_fixture.git(remote, "branch", "--list", "docs-sync/*"), "")
        fresh = self.fixture.path / "settlement-retry-checkout"
        sync_fixture.git(self.fixture.path, "clone", str(remote), str(fresh))
        run = make_run(self.fixture, "settlement-retry-run")
        self.run_draft(run=run, root=fresh, attempt=2)
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])
        self.assertEqual(sync_fixture.git(remote, "rev-parse", "refs/heads/sync-journal"), tip)
        self.assert_charged(fresh, ["anthropic", "openai"])

    def test_handoff_batch_mismatch_leaves_remote_journal_unchanged(self):
        self.run_draft()
        handoff = self.path / "handoff"
        shutil.copytree(self.run / "draft", handoff)
        shutil.copyfile(self.run / "impact.json", handoff / "impact.json")
        impact_path = self.run / "impact.json"
        impact = vc.read_json(impact_path)
        refs = sync_fixture.git(self.remote, "show-ref")
        runner = sync_fixture.FakeGitHubRunner(self.hub, self.gh)
        with self.subTest(mismatch="inspection batch"):
            write_json(impact_path, dict(impact, batch_date="2026-11-26"))
            with self.assertRaisesRegex(ValueError, "journal entry does not match inspected batch"):
                persist_usage(self.run, runner, draft_dir=handoff)
            self.assertEqual(sync_fixture.git(self.remote, "show-ref"), refs)
        with self.subTest(mismatch="remote reservation owner"):
            write_json(impact_path, impact)
            path = handoff / "journal.jsonl"
            records = list(local_entries(path).values())
            records[-1]["reservation_owner"] = "1:2"
            path.write_text("".join(json.dumps(entry) + "\n" for entry in records), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "journal entry does not match a durable reservation"):
                persist_usage(self.run, runner, draft_dir=handoff)
            self.assertEqual(sync_fixture.git(self.remote, "show-ref"), refs)

    def test_review_settlement_must_price_reported_usage(self):
        self.review_usage(cached=0)
        path, entries, review, runner = self.usage_handoff("openai")
        self.assertEqual((review["input_tokens"], review["output_tokens"]), (1000, 100))
        self.assertEqual(review["estimated_usd"], 0.003)
        review["estimated_usd"] = 0
        self.assert_settlement_rejected(path, entries, runner)
        review["estimated_usd"] = 0.003
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        persist_usage(self.run, runner)
        self.assertEqual(self.remote_history()[review["job_id"]], review)

    def test_review_settlement_prices_cache_reads_separately(self):
        self.review_usage(cached=300)
        path, entries, review, runner = self.usage_handoff("openai")
        self.assertEqual(review["estimated_usd"], 0.00243)
        for incorrect in (0.0024, 0.003):
            review["estimated_usd"] = incorrect
            self.assert_settlement_rejected(path, entries, runner)
        review["estimated_usd"] = 0.00243
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        persist_usage(self.run, runner)
        self.assertEqual(self.remote_history()[review["job_id"]], review)

    def test_fallback_settlement_retains_reservation_when_usage_is_folded(self):
        self.run_draft(replay=Replay(self.fixture.head, anthropic="fallback"))
        path, entries, draft_entry, runner = self.usage_handoff("anthropic")
        reservation = self.remote_history()[draft_entry["job_id"]]
        self.assertEqual(draft_entry["model"], "claude-opus-4-8")
        generated = draft_entry["estimated_usd"]
        draft_entry["estimated_usd"] = 0
        self.assert_settlement_rejected(path, entries, runner)
        self.assertEqual(generated, reservation["estimated_usd"])
        draft_entry["estimated_usd"] = generated
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        persist_usage(self.run, runner)
        self.assertEqual(self.remote_history()[draft_entry["job_id"]], draft_entry)

    def test_draft_settlement_prices_cache_writes_at_the_input_tier(self):
        fixtures = self.path / "tiered-usage"
        shutil.copytree(FIXTURES, fixtures)
        path = fixtures / "anthropic/success.json"
        data = json.loads(path.read_text().replace("claude-opus-5-5", "claude-haiku-5-5"))
        del data["exchanges"][0]["request"]["body"]["fallbacks"]
        usage = data["exchanges"][-1]["response"]["body"]["usage"]
        usage.update(input_tokens=99_900, cache_read_input_tokens=200, cache_creation_input_tokens=1_000)
        write_json(path, data)
        with patch(f"{__name__}.FIXTURES", fixtures):
            self.run_draft(settings=dict(SETTINGS, ANTHROPIC_MODEL="claude-haiku-5-5"))
        path, entries, entry, runner = self.usage_handoff("anthropic")
        self.assertEqual(entry["input_tokens"], 101_100)
        self.assertEqual(entry["estimated_usd"], 0.05096)
        entry["estimated_usd"] = 0.010192
        self.assert_settlement_rejected(path, entries, runner)
        entry["estimated_usd"] = 0.05096
        path.write_text("".join(json.dumps(item) + "\n" for item in entries), encoding="utf-8")
        persist_usage(self.run, runner)
        self.assertEqual(self.remote_history()[entry["job_id"]], entry)

    def test_legacy_settlement_without_call_usage_must_cover_reservation(self):
        self.run_draft()
        path, entries, review, runner = self.usage_handoff("openai")
        reservation = self.remote_history()[review["job_id"]]
        review.pop("usage_scope", None)
        self.assert_settlement_rejected(path, entries, runner)
        review["estimated_usd"] = reservation["estimated_usd"]
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        persist_usage(self.run, runner)
        self.assertEqual(self.remote_history()[review["job_id"]], review)

    def test_mismatching_remote_settlement_keeps_both_budgets_charged(self):
        self.review_usage(cached=0)
        _, _, review, runner = self.usage_handoff("openai")
        tip = remote_journal_tip(self.hub)
        files = branch_entries(self.hub, commit=tip)
        journal_path, = files
        commit = write_commit(self.hub, tip, files, {journal_path: [dict(review, estimated_usd=0)]}, {})
        runner.git("push", "origin", f"{commit}:refs/heads/sync-journal")
        self.assert_charged(self.hub, ["anthropic", "openai"])
        persist_usage(self.run, runner)
        self.assertEqual(self.remote_history()[review["job_id"]], review)

    def test_journal_append_rejects_mismatching_settlement(self):
        self.run_draft()
        _, _, review, runner = self.usage_handoff("openai")
        refs = sync_fixture.git(self.remote, "show-ref")
        tip = remote_journal_tip(self.hub)
        with self.assertRaisesRegex(ValueError, "conflicting usage for a recorded job ID"):
            append_to_branch(runner, {review["job_id"]: dict(review, estimated_usd=0)}, {}, parent=tip)
        self.assertEqual(sync_fixture.git(self.remote, "show-ref"), refs)

    def test_local_reuse_rejects_mismatching_settlement(self):
        self.run_draft()
        path, entries, review, _ = self.usage_handoff("openai")
        review["estimated_usd"] = 0
        path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        self.assertEqual(self.run_draft(prepare=False).get("reason"), "reservation_unconfirmed")
        self.assertEqual(self.replay.calls, ["anthropic", "openai"])

    def test_failed_draft_without_status_renders_failure(self):
        self.checkout()
        with patch.dict(os.environ, {"HUB_DRAFT_RESULT": "failure"}), redirect_stdout(io.StringIO()):
            self.publish_run()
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
            self.publish_run()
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
            self.assertNotIn("setup-node", step.get("uses", ""))
        inspect_download = next(step for step in publish_job["steps"] if step.get("with", {}).get("name") == "docs-sync")
        self.assertLess(publish_job["steps"].index(inspect_download), publish_job["steps"].index(persist_step))
        draft_download = next(step for step in publish_job["steps"] if "artifact_name" in step.get("with", {}).get("name", ""))
        self.assertLess(publish_job["steps"].index(draft_download), publish_job["steps"].index(persist_step))
        self.assertNotEqual(inspect_download["with"]["path"], draft_download["with"]["path"])
        self.assertEqual(jobs["key-check"]["permissions"], {})
        self.assertEqual(jobs["reserve"]["permissions"], {"contents": "write"})
        self.assertIn("reserve", draft_job["needs"])
