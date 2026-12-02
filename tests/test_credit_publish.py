"""Offline credit workflow and publication regressions."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import yaml

import test_credit_audit as audit_fixture
import test_sync as fixture
from automation.credit.audit import CREDIT_AUDIT
from automation.published import published_tree
from automation.render import escape_text, render_source
from automation.sync.artifacts import write_json
from automation.sync.draft import artifact_names
from automation.sync.evidence import manifest_digest
from automation.sync.journal import entry_json, find_entry, job_id, journal_history, remote_journal_tip
from automation.sync.model_output import bind_review
from automation.sync.pages import document_slug
from automation.sync.publish import Runner, batch_branch
from automation.sync.reserve import reserve
from scripts import validate_contracts as contracts

ROOT = fixture.ROOT
FIXTURES = ROOT / "tests/fixtures/contracts"
ENABLED = dict(audit_fixture.ENABLED, GIT_ALLOW_PROTOCOL="file")


class CreditWorkflowTests(unittest.TestCase):
    def test_workflow_defaults_dependencies_and_gates(self):
        workflow = yaml.load((ROOT / ".github/workflows/credit-audit.yml").read_text(), Loader=yaml.BaseLoader)
        triggers = workflow["on"]
        self.assertEqual(set(triggers), {"schedule", "workflow_dispatch"})
        self.assertEqual(triggers["schedule"], [{"cron": "40 12 * * 0"}])
        self.assertEqual({k: v for k, v in triggers["workflow_dispatch"]["inputs"]["dry_run"].items()
                          if k != "description"}, {"type": "boolean", "default": "true"})
        self.assertEqual(workflow["concurrency"], {
            "group": "${{ inputs.dry_run && 'credit-dry-run' || 'docs-sync' }}", "cancel-in-progress": "false",
        })
        self.assertEqual(workflow["env"]["SPARE_CREDIT_ENABLED"], "${{ vars.SPARE_CREDIT_ENABLED || 'false' }}")
        jobs = workflow["jobs"]
        self.assertEqual(list(jobs), ["select", "key-check", "reserve", "draft", "publish"])
        self.assertEqual(jobs["select"]["if"], "vars.SPARE_CREDIT_ENABLED == 'true' || inputs.dry_run")
        common = [
            "vars.SPARE_CREDIT_ENABLED == 'true'", "vars.EXTERNAL_LLM_ENABLED == 'true'",
            "!inputs.dry_run", "github.ref_name == github.event.repository.default_branch",
        ]
        for name, needs, extra in (
            ("key-check", ["select"], ["needs.select.outputs.ready == 'true'"]),
            ("reserve", ["select", "key-check"],
             ["needs.key-check.outputs.anthropic == 'true'", "needs.key-check.outputs.openai == 'true'"]),
            ("draft", ["select", "reserve"], []),
            ("publish", ["select", "key-check", "draft"],
             ["!cancelled()", "needs.select.result == 'success'", "needs.draft.outputs.artifact_id != ''"]),
        ):
            with self.subTest(job=name):
                condition = jobs[name]["if"].removeprefix("${{ ").removesuffix(" }}")
                self.assertCountEqual(condition.split(" && "), common + extra)
                self.assertEqual(jobs[name]["needs"], needs)
        select = jobs["select"]["steps"]
        shell = "\n".join(step.get("run", "") for step in select)
        self.assertIn('plan "${plan_flags[@]}"', shell)
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', shell)
        self.assertTrue(any(step.get("env", {}).get("DRY_RUN") == "${{ inputs.dry_run }}" for step in select))
        self.assertIn('if [[ "$DRY_RUN" == true ]]; then plan_flags+=(--dry-run); fi', shell)
        for forbidden in ("git push", "automation.credit reserve", "automation.credit draft", "automation.credit publish"):
            self.assertNotIn(forbidden, shell)
        upload, = [step for step in select if step.get("uses", "").startswith("actions/upload-artifact@")]
        self.assertCountEqual(upload["if"].split(" && "), common + ["steps.plan.outputs.ready == 'true'"])
        self.assertEqual(upload["with"].get("retention-days"), "1")
        self.assertNotIn("/inspection", upload["with"]["path"])


class CreditContractTests(unittest.TestCase):
    def test_published_pages_resolve_all_current_bundles_alongside_collector_specs(self):
        from automation.credit.publish import published_pages

        bundles = {}
        with published_tree(ROOT) as (tree, _):
            for path in (tree / "atlas/bundles").glob("*.json"):
                bundle = contracts.read_json(path)
                bundles[bundle["target_doc_id"]] = bundle
        self.assertTrue(bundles)
        pages = published_pages(ROOT, bundles)
        self.assertEqual(set(pages), set(bundles))
        self.assertTrue(all(pages.values()))

    def test_record_fixtures_and_committed_atlas_records_are_checked(self):
        validator = contracts.read_validators(contracts.ValidationResult())["credit_audit_record"]
        good = contracts.read_json(FIXTURES / "credit-audit-record.json")
        bad = contracts.read_json(FIXTURES / "credit-audit-record-invalid.json")
        self.assertFalse(contracts.schema_issues(good, "record", validator))
        self.assertTrue(contracts.schema_issues(bad, "record", validator))
        for record in (
            dict(good, status="verified"),
            dict(good, pin="main"),
            dict(good, artifacts=dict(good["artifacts"], proposal="atlas/proposals/daily.json")),
            dict(good, actions=[dict(good["actions"][0], payload="raw evidence")]),
            dict(good, actions=[dict(good["actions"][0], source_refs=[{"kind": "git", "text": "raw evidence"}])]),
        ):
            with self.subTest(record=record):
                self.assertTrue(contracts.schema_issues(record, "record", validator))
        with tempfile.TemporaryDirectory() as temporary:
            atlas = Path(temporary)
            write_json(atlas / "audits/features-stable.json", good)
            self.assertEqual(contracts.validate_audit_records(atlas).issues, [])
            write_json(atlas / "audits/features-stable.json", bad)
            self.assertTrue(contracts.validate_audit_records(atlas).issues)


class CreditRunner(Runner):
    def __init__(self, root):
        super().__init__(root)
        self.prs = []
        self.events = []
        self.gate_error = None

    def git(self, *args, **kwargs):
        if args[0] == "push":
            self.events.append(("push", args[-1]))
        return super().git(*args, **kwargs)

    def gates(self):
        self.events.append(("gates",))
        if self.gate_error:
            raise self.gate_error
        return ["Contracts", "Docs", "Workflow policy", "Unit tests", "MDX", "Build"]

    def gh(self, *args, **kwargs):
        self.prs.append(args)
        output = "[]" if args[:2] == ("pr", "list") else "https://example.invalid/audit/1"
        return subprocess.CompletedProcess(args, 0, stdout=output)


class CreditPublishTests(unittest.TestCase):
    def setUp(self):
        audit = audit_fixture.AuditTests()
        self.addCleanup(audit.doCleanups)
        audit.setUp()
        self.hub, self.run_dir = audit.hub, audit.run_dir
        audit.setup.spec("stable", [fixture.locator("same", "unchanged.ts", 1)])
        bundle = audit.setup.published_bundle("stable")
        cited = render_source(bundle["sources"][0])
        self.page = Path("apps/docs/content/docs/features/stable/overview.mdx")
        fixture.write(self.hub, self.page, f"""---
title: Fixture
description: Pinned fixture
status: verified
feature_bundle: stable
source_repository: {fixture.REPOSITORY}
source_revision: {audit.setup.base}
---
- Existing unsupported claim. {cited}
""")
        _, self.impact = audit.plan(remote=True)
        self.doc, = self.impact["documents"]
        self.env = audit.env
        self.runner = CreditRunner(self.hub)
        self.prevalidated_history = {}
        self.branch = batch_branch(self.impact["batch_date"], spec=CREDIT_AUDIT)
        self.main_sha = fixture.git(self.hub, "rev-parse", "HEAD").strip()
        fixture.git(self.hub, "switch", "--detach")
        self.target = self.run_dir / "credit-draft/features-stable"
        self.proposal = dict(doc_id=self.doc["doc_id"], bundle_id=bundle["bundle_id"], status="draft",
                             title="Draft", source_revision=self.impact["head"], unknowns=[], review_required=True,
                             sections=[{"heading": "Claims", "claims": [
                                 {"text": "Check this claim.", "source_refs": ["same"]},
                             ]}])
        value = {"verdicts": [{"section_index": 0, "claim_index": 0, "verdict": "needs_revision",
                               "source_refs": ["same"], "note": "Synthetic review note."}],
                 "missing_evidence": ["Synthetic gap detail."]}
        self.review = bind_review(value, self.proposal, "gpt-6.2-sol")
        write_json(self.target / "proposal.json", self.proposal)
        write_json(self.target / "verdicts.json", self.review["verdicts"])
        write_json(self.target / "missing-evidence.json", self.review["missing_evidence"])
        write_json(self.target.parent / "status.json", {"state": "completed", "documents": {
            self.doc["doc_id"]: {"draft": "succeeded", "review": "succeeded"},
        }})

    def prepare_settlements(self, *, bad_review=False):
        if bad_review:
            self.review["verdicts"][0]["reviewer"]["id"] = "wrong-model"
            write_json(self.target / "verdicts.json", self.review["verdicts"])
        reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
        history = journal_history(self.hub, remote_journal_tip(self.hub))
        entries = []
        for stage, value in (("draft", self.proposal), ("review", self.review)):
            prior = find_entry(history, self.impact, self.doc, stage, spec=CREDIT_AUDIT)
            entries.append(dict(prior, outcome="succeeded", result_hash=contracts.proposal_hash(value)))
        (self.target.parent / "journal.jsonl").write_text("".join(map(entry_json, entries)), encoding="utf-8")

    def publish(self, **kwargs):
        from automation.credit.publish import publish

        return publish(self.run_dir, self.hub, runner=self.runner, **kwargs)

    def assert_no_audit_push(self):
        self.assertFalse(any(event[0] == "push" and event[1].endswith(self.branch) for event in self.runner.events))
        self.assertEqual(self.runner.prs, [])
        self.assertEqual(fixture.git(self.hub, "ls-remote", "origin", "refs/heads/main").split()[0], self.main_sha)

    def test_disabled_gates_precede_runner_and_cli_dispatch(self):
        from automation.credit.__main__ import main

        for env in ({}, {"EXTERNAL_LLM_ENABLED": "false"}, {"SPARE_CREDIT_ENABLED": "false"},
                    {"SYNC_OPENAI_KEY_PRESENT": "false"}, {"SYNC_ANTHROPIC_KEY_PRESENT": "false"}):
            with (self.subTest(env=env),
                  patch.dict(os.environ, env and (self.env | env), clear=True),
                  patch("automation.credit.publish.read_impact", side_effect=AssertionError("read impact")),
                  patch("automation.credit.__main__.publish") as cli):
                self.publish()
                self.assertEqual(main(["publish", "--run-dir", str(self.run_dir), "--hub-root", str(self.hub)]), 0)
                cli.assert_not_called()
        self.assertEqual(self.runner.events, [])
        self.assert_no_audit_push()

    def test_unreserved_or_unsettled_success_is_refused(self):
        with patch.dict(os.environ, self.env, clear=True):
            for already_reserved in (False, True):
                with self.subTest(already_reserved=already_reserved):
                    if already_reserved:
                        reserve(self.run_dir, self.hub, review_key_present=True, spec=CREDIT_AUDIT)
                    with self.assertRaisesRegex(ValueError, "settled journal"):
                        self.publish()
                    self.assert_no_audit_push()

    def test_durable_settlement_is_required_for_handoff(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.prepare_settlements()
            bare = self.hub.parent / "hub.git"
            fixture.git(bare, "update-ref", "-d", "refs/heads/sync-journal")
            with self.assertRaisesRegex(ValueError, "durable reservation"):
                self.publish()
            self.assert_no_audit_push()

    def test_review_binding_failure_blocks_audit_push(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.prepare_settlements(bad_review=True)
            with self.assertRaisesRegex(ValueError, "answering model"):
                self.publish()
        self.assert_no_audit_push()

    def test_mismatched_manifest_stops_before_settlement(self):
        with (
            patch.dict(os.environ, self.env | {"SYNC_INSPECT_DIGEST": "wrong-digest"}, clear=True),
            patch("automation.credit.publish.persist_usage") as persist,
        ):
            with self.assertRaisesRegex(ValueError, "manifest digest"):
                self.publish()
            persist.assert_not_called()
        self.assert_no_audit_push()

    def test_failed_gate_preserves_settlements_and_blocks_audit_push(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.prepare_settlements()
            self.runner.gate_error = ValueError("gate failed")
            with self.assertRaisesRegex(ValueError, "gate failed"):
                self.publish()
            history = journal_history(self.hub, remote_journal_tip(self.hub))
            self.assertEqual({entry["outcome"] for entry in history.values()}, {"succeeded"})
        self.assert_no_audit_push()

    def test_prior_batch_with_page_status_edit_is_refused(self):
        with patch.dict(os.environ, self.env, clear=True):
            self.prepare_settlements()
            fixture.git(self.hub, "switch", "-c", self.branch)
            page = self.hub / self.page
            page.write_text(page.read_text().replace("status: verified", "status: draft"))
            fixture.commit(self.hub, "malformed audit branch")
            fixture.git(self.hub, "push", "origin", f"HEAD:{self.branch}")
            fixture.git(self.hub, "switch", "--detach", self.main_sha)
            with self.assertRaisesRegex(ValueError, "unmanaged credit output"):
                self.publish()
        self.assertNotIn(("gates",), self.runner.events)
        self.assert_no_audit_push()

    def test_staged_page_status_edit_is_refused_before_commit(self):
        def simulate_gate_side_effect():
            page = self.hub / self.page
            page.write_text(page.read_text().replace("status: verified", "status: draft"))
            self.runner.git("add", "--", self.page.as_posix())
            return []

        with patch.dict(os.environ, self.env, clear=True):
            self.prepare_settlements()
            with patch.object(self.runner, "gates", side_effect=simulate_gate_side_effect):
                with self.assertRaisesRegex(ValueError, "unmanaged credit output"):
                    self.publish()
            self.assertEqual(fixture.git(self.hub, "rev-parse", "HEAD").strip(), self.main_sha)
            self.assert_no_audit_push()

    def test_publishes_only_valid_credit_outputs_and_lists_actions(self):
        from automation.credit.__main__ import main

        with patch.dict(os.environ, self.env, clear=True):
            self.prepare_settlements()
            flags = ["--run-dir", str(self.run_dir), "--hub-root", str(self.hub)]
            with patch("automation.credit.__main__.publish", side_effect=lambda *a, **kw: self.publish(**kw)):
                self.assertEqual(main(["publish", *flags, "--journal-only"]), 0)
                self.assertEqual([event[0] for event in self.runner.events], ["push"])
                self.assertEqual(main(["publish", *flags]), 0)
            self.assertEqual(self.runner.events, [
                ("push", next(event[1] for event in self.runner.events if event[1].endswith("/sync-journal"))),
                ("gates",),
                ("push", f"HEAD:refs/heads/{self.branch}"),
            ])
            self.assertEqual(fixture.git(self.hub, "ls-remote", "origin", "refs/heads/main").split()[0], self.main_sha)
        relative = Path("atlas/audits/features-stable.json")
        record = json.loads((self.hub / relative).read_text())
        self.assertEqual(contracts.validate_audit_records(self.hub / "atlas").issues, [])
        self.assertEqual(record["pin"], self.impact["head"])
        self.assertEqual(record["models"], {"draft": "claude-opus-5-5", "review": "gpt-6.2-sol"})
        self.assertEqual([action["reason"] for action in record["actions"]],
                         ["unsupported", "needs_revision", "missing_evidence"])
        self.assertEqual(record["verdicts"], [{"section_index": 0, "claim_index": 0, "verdict": "needs_revision"}])
        self.assertNotIn("Synthetic gap detail.", json.dumps(record))
        paths = fixture.git(self.hub, "diff", "--name-only", self.main_sha, "HEAD").splitlines()
        self.assertCountEqual(paths, [relative.as_posix(), *record["artifacts"].values()])
        args, = [call for call in self.runner.prs if call[:2] == ("pr", "create")]
        body = args[args.index("--body") + 1]
        for phrase in ("조치 목록", "Existing unsupported claim", "Check this claim", "누락"):
            self.assertIn(phrase, body)
        self.assertNotIn("Synthetic gap detail.", body)

    def publish_prevalidated(self, names, stamp, *, open_pr=False, pin=None):
        # Replay the publication boundary with outputs from distinct successful audits.
        record_fixture = contracts.read_json(FIXTURES / "credit-audit-record.json")
        documents, files, records = [], {}, {}
        pin = pin or self.impact["head"]
        impact = dict(self.impact, documents=documents, head=pin, base=pin,
                      input_hash=contracts.proposal_hash([names, stamp, pin]))
        settled = {}
        for name in names:
            doc_id = f"features/{name}"
            doc = dict(self.doc, doc_id=doc_id)
            documents.append(doc)
            paths = artifact_names(self.impact, doc, spec=CREDIT_AUDIT)
            record = dict(
                record_fixture, doc_id=doc_id, pin=pin, audited_at=stamp,
                actions=[dict(record_fixture["actions"][0], text=f"Review {name} as of {stamp}")],
                artifacts=dict(zip(("proposal", "review", "receipt"), map(str, paths))),
            )
            proposal = dict(self.proposal, doc_id=doc_id, source_revision=pin, title=f"Proposal for {name} at {stamp}")
            review = bind_review(self.review, proposal, record["models"]["review"])
            for stage, value in (("draft", proposal), ("review", review)):
                key = job_id(impact, doc, stage, spec=CREDIT_AUDIT)
                settled[key] = {
                    "job_kind": CREDIT_AUDIT.job_kind, "doc_id": doc_id, "source_repository": impact["repository"],
                    "source_revision": impact["head"], "base_revision": impact["base"], "recorded_at": stamp,
                    "reservation_owner": "fixture", "outcome": "succeeded", "sensitivity": "public",
                    "result_hash": contracts.proposal_hash(value), "model": record["models"][stage],
                }
            path = Path(f"atlas/audits/{document_slug(doc_id)}.json")
            records[path] = record
            for output, value in zip((*paths, path), (
                proposal, review, {"input_hash": impact["input_hash"]}, record,
            )):
                files[output] = json.dumps(value).encode("utf-8")
        write_json(self.target.parent / "status.json", {"state": "completed", "documents": {
            doc["doc_id"]: {"draft": "succeeded", "review": "succeeded"} for doc in documents
        }})
        fixture.git(self.hub, "switch", "--detach", "refs/remotes/origin/main")
        pr = {"number": 1, "url": "https://example.invalid/audit/1", "headRefName": self.branch,
              "baseRefName": "main", "isCrossRepository": False}
        gh = self.runner.gh

        def respond(*args, **kwargs):
            result = gh(*args, **kwargs)
            if open_pr and args[:2] == ("pr", "list"):
                result.stdout = json.dumps([pr])
            return result

        with (
            patch.dict(os.environ, self.env | {"SYNC_INSPECT_DIGEST": manifest_digest(impact)}, clear=True),
            patch("automation.credit.publish.read_impact", return_value=impact),
            patch("automation.credit.publish.persist_usage", return_value=(self.prevalidated_history, settled)),
            patch("automation.credit.publish.audit_files", return_value=(files.copy(), records)),
            patch.object(self.runner, "gh", side_effect=respond),
        ):
            self.publish()
        self.prevalidated_history.update(settled)
        return files

    def assert_published_outputs(self, expected):
        remote = f"refs/remotes/origin/{self.branch}"
        paths = fixture.git(self.hub, "diff", "--name-only", "refs/remotes/origin/main", remote).splitlines()
        self.assertCountEqual(paths, list(map(str, expected)))
        for path, contents in expected.items():
            self.assertEqual(fixture.git(self.hub, "show", f"{remote}:{path}").encode(), contents)

    def test_disjoint_same_day_runs_keep_all_records_artifacts_and_pr_actions(self):
        first = self.publish_prevalidated(("alpha", "beta"), "2026-12-03T01:00:00Z")
        # A new default-branch commit makes checkout_batch rebuild the branch tree.
        fixture.git(self.hub, "switch", "--detach", self.main_sha)
        fixture.write(self.hub, Path("README.md"), "Advanced default branch\n")
        fixture.commit(self.hub, "Advance default branch between audits")
        fixture.git(self.hub, "push", "origin", "HEAD:refs/heads/main")
        second = self.publish_prevalidated(("gamma", "delta"), "2026-12-03T02:00:00Z", open_pr=True, pin="f" * 40)
        self.assert_published_outputs(first | second)
        edit, = [call for call in self.runner.prs if call[:2] == ("pr", "edit")]
        body = edit[edit.index("--body") + 1]
        for name in ("alpha", "beta", "gamma", "delta"):
            self.assertIn(f"Review {name} as of", body)

    def assert_disjoint_rerun_refuses(self, corrupt, error):
        first = self.publish_prevalidated(("alpha", "beta"), "2026-12-03T01:00:00Z")
        alpha = Path("atlas/audits/features-alpha.json")
        record = json.loads(first[alpha])
        proposal_path = Path(record["artifacts"]["proposal"])
        path, value = corrupt(alpha, record, proposal_path, json.loads(first[proposal_path]))
        write_json(self.hub / path, value)
        fixture.commit(self.hub, "Corrupt carried audit")
        fixture.git(self.hub, "push", "origin", f"HEAD:refs/heads/{self.branch}")
        self.runner.events.clear()
        self.runner.prs.clear()
        with self.assertRaisesRegex(ValueError, error):
            self.publish_prevalidated(("gamma", "delta"), "2026-12-03T02:00:00Z", open_pr=True)
        self.assertEqual(self.runner.events, [])
        self.assert_no_audit_push()

    def test_disjoint_rerun_refuses_empty_prior_proposal(self):
        self.assert_disjoint_rerun_refuses(
            lambda _path, _record, proposal_path, _proposal: (proposal_path, {}), "settled journal",
        )

    def test_disjoint_rerun_refuses_changed_prior_proposal(self):
        self.assert_disjoint_rerun_refuses(
            lambda _path, _record, proposal_path, proposal: (proposal_path, dict(proposal, title="Changed proposal")),
            "settled journal",
        )

    def test_disjoint_rerun_refuses_disagreeing_prior_verdict_summary(self):
        self.assert_disjoint_rerun_refuses(
            lambda path, record, _proposal_path, _proposal: (
                path, dict(record, verdicts=[dict(record["verdicts"][0], verdict="verified")]),
            ),
            "prior audit record summary",
        )

    def test_same_day_reaudit_replaces_record_artifacts_and_pr_actions(self):
        old = "2026-12-03T01:00:00Z"
        new = "2026-12-03T02:00:00Z"
        self.publish_prevalidated(("alpha",), old)
        expected = self.publish_prevalidated(("alpha",), new, open_pr=True)
        self.assert_published_outputs(expected)
        edit, = [call for call in self.runner.prs if call[:2] == ("pr", "edit")]
        body = edit[edit.index("--body") + 1]
        self.assertEqual(body.count("Review alpha as of"), 1)
        self.assertIn(escape_text(f"Review alpha as of {new}"), body)

    def test_replaying_older_or_equal_audit_keeps_current_record_and_artifacts(self):
        expected = self.publish_prevalidated(("alpha",), "2026-12-03T02:00:00Z")
        for stamp in ("2026-12-03T10:00:00+09:00", "2026-12-03T11:00:00+09:00"):
            with self.subTest(stamp=stamp):
                self.publish_prevalidated(("alpha",), stamp, open_pr=True)
                self.assert_published_outputs(expected)

    def test_refuses_invalid_prior_outputs_before_gates_or_publication(self):
        first = self.publish_prevalidated(("alpha", "beta"), "2026-12-03T01:00:00Z")
        alpha = Path("atlas/audits/features-alpha.json")
        record = json.loads(first[alpha])
        beta = json.loads(first[Path("atlas/audits/features-beta.json")])
        wrong_refs = dict(record["artifacts"], proposal=beta["artifacts"]["proposal"])
        proposal = Path(record["artifacts"]["proposal"])
        for path, contents, error in (
            (alpha, json.dumps(dict(record, pin="invalid")).encode(), "credit_audit_record"),
            (alpha, json.dumps(dict(record, doc_id=beta["doc_id"])).encode(), "filename does not match"),
            (alpha, json.dumps(dict(record, artifacts=wrong_refs)).encode(), "mismatched artifact paths"),
            (proposal, None, "artifact is missing or invalid"),
            (proposal, b"[]", "artifact is missing or invalid"),
            (proposal, alpha, "prior audit output is not a regular file"),
        ):
            with self.subTest(path=path, error=error):
                target = self.hub / path
                if isinstance(contents, Path):
                    target.unlink()
                    target.symlink_to(self.hub / contents)
                elif contents is None:
                    target.unlink()
                else:
                    target.write_bytes(contents)
                fixture.commit(self.hub, "Corrupt prior audit output")
                fixture.git(self.hub, "push", "origin", f"HEAD:refs/heads/{self.branch}")
                self.runner.events.clear()
                self.runner.prs.clear()
                with self.assertRaisesRegex(ValueError, error):
                    self.publish_prevalidated(("gamma",), "2026-12-03T02:00:00Z", open_pr=True)
                self.assertEqual(self.runner.events, [])
                self.assertEqual(self.runner.prs, [])
                if target.is_symlink():
                    target.unlink()
                target.write_bytes(first[path])

    def test_refuses_prior_and_current_docs_with_the_same_slug(self):
        self.publish_prevalidated(("alpha-beta",), "2026-12-03T01:00:00Z")
        with self.assertRaisesRegex(ValueError, "audit documents share a record path"):
            self.publish_prevalidated(("alpha/beta",), "2026-12-03T02:00:00Z", open_pr=True)
