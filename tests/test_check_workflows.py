import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_workflows import (  # noqa: E402
    DEFAULT_POLICY_FILE,
    DEFAULT_WORKFLOWS_DIR,
    ROOT,
    PolicyError,
    check_workflows,
)

COMPLIANT_DIR = ROOT / "tests" / "fixtures" / "workflows" / "compliant"
INVALID_DIR = ROOT / "tests" / "fixtures" / "workflows" / "invalid"
SCRIPT = ROOT / "scripts" / "check_workflows.py"


def _write_case(tmp: Path, workflow_name: str, workflow_content: str, jobs_policy: dict) -> tuple[Path, Path]:
    wf_dir = tmp / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    (wf_dir / workflow_name).write_text(workflow_content, encoding="utf-8")
    policy_path = tmp / "workflow-policy.json"
    policy_path.write_text(
        json.dumps({"workflows": {workflow_name: {"jobs": jobs_policy}}}, indent=2),
        encoding="utf-8",
    )
    return wf_dir, policy_path


class CheckWorkflowsTests(unittest.TestCase):
    def _check_expression(self, expression, location, *, write=False, allowed_secrets=()):
        # Synthetic workflow. The checker reads it as data and does not execute its steps.
        value = "${{ " + expression + " }}"
        permissions = {"contents": "write" if write else "read"}
        step = {"run": 'printf "%s\\n" "$VALUE"'}
        job = {
            "runs-on": "ubuntu-latest",
            "timeout-minutes": 5,
            "permissions": permissions,
            "steps": [step],
        }
        workflow = {"on": "workflow_dispatch", "jobs": {"j": job}}
        if location == "workflow-env":
            workflow["env"] = {"VALUE": value}
        elif location == "job-env":
            job["env"] = {"VALUE": value}
        elif location == "step-env":
            step["env"] = {"VALUE": value}
        elif location == "run":
            step["run"] = f'printf "%s\\n" "{value}"'
        else:
            step[location] = expression
        with tempfile.TemporaryDirectory() as tmp:
            wf_dir, policy_path = _write_case(
                Path(tmp), "expr.yml", yaml.safe_dump(workflow),
                {"j": {"permissions": permissions, "secrets": list(allowed_secrets), "external_repo": None}},
            )
            return check_workflows(wf_dir, policy_path)

    def test_secret_spellings_obey_all_scope_and_privilege_rules(self):
        for expr in ("secrets.KEY", "secrets['KEY']", 'secrets["KEY"]', "SeCrEtS[ \t'kEy' ]", "SECRETS.key"):
            for location, write, allowed, expected in (
                ("workflow-env", False, ("KEY",), ["WF-SECRETS"]),
                ("job-env", False, (), ["WF-SECRETS"]),
                ("job-env", False, ("KEY",), []),
                ("job-env", True, ("KEY",), ["WF-SECRET-WRITE"]),
            ):
                with self.subTest(expr=expr, location=location, write=write, allowed=allowed):
                    violations = self._check_expression(expr, location, write=write, allowed_secrets=allowed)
                    self.assertEqual([v.rule_id for v in violations], expected)

    def test_untrusted_expression_spellings_require_env_handover(self):
        for expressions in (
            ("github.event.issue.title", "github['event'].issue.title", 'GitHub[ "EvEnT" ][ "issue" ].title'),
            ("github.head_ref", "github['head_ref']", 'GitHub[ "HEAD_REF" ]'),
            ("github.ref_name", "github['ref_name']", 'GitHub[ "REF_NAME" ]'),
            ("inputs.branch", "inputs['branch']", 'InPuTs[ "BRANCH" ]'),
            ("steps.a.outputs.b", "steps['a'].outputs.b", 'StEpS[ "a" ][ "OuTpUtS" ][ "b" ]'),
            ("needs.a.outputs.b", "needs['a']['outputs']['b']", 'NeEdS[ "a" ][ "OuTpUtS" ][ "b" ]'),
        ):
            for expr in expressions:
                with self.subTest(expr=expr):
                    violations = self._check_expression(expr, "run")
                    self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-IN-RUN"])
                    self.assertEqual(self._check_expression(expr, "job-env"), [])
        self.assertEqual(self._check_expression("needs.inspect.outputs.decision == 'draft'", "if"), [])

    def test_event_array_index_passes_through_env_and_implicit_conditions(self):
        for location, expr in (
            ("workflow-env", "github.event.commits[0].id"),
            ("job-env", "github['event']['commits'][12]['id']"),
            ("step-env", 'GitHub [ "EvEnT" ].CoMmItS [ 0 ] .ID'),
            ("if", "github.event.commits[0].id != ''"),
            ("job-env", "github.event.commits[0].added[1]"),
            ("job-env", "github.event.pull_request.labels[007].name"),
            ("step-env", "github.event.workflow_run.pull_requests[0]['number']"),
        ):
            with self.subTest(location=location, expr=expr):
                self.assertEqual(self._check_expression(expr, location), [])

    def test_event_array_index_requires_env_handover_in_run(self):
        for expr in (
            "github.event.commits[0].id",
            "github['event']['commits'][12]['id']",
            'GitHub [ "EvEnT" ].CoMmItS [ 0 ] .ID',
            "github.event.commits[0].added[1]",
            "github.event.pull_request.labels[0].name",
        ):
            with self.subTest(expr=expr):
                violations = self._check_expression(expr, "run")
                self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-IN-RUN"])

    def test_event_array_index_keeps_parsing_following_selectors(self):
        for tail in ("[matrix.key]", "[format('id')]", ".*", "[*]", ".added[github.run_attempt]", ".added['1']"):
            for location in ("job-env", "run"):
                with self.subTest(tail=tail, location=location):
                    violations = self._check_expression(f"github.event.commits[0]{tail}", location)
                    self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-PATH"])

    def test_event_array_rejects_non_integer_selectors(self):
        for key in (
            "matrix.key", "format('0')", "*", "0.5", "-1", "'0'", '"0"', "0x0", "0 + 1", "1 2",
            "' 0 '", "'1e0'", "'0x0'", "''",
        ):
            for location in ("job-env", "run"):
                with self.subTest(key=key, location=location):
                    violations = self._check_expression(f"github.event.commits[{key}].id", location)
                    self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-PATH"])

    def test_integer_indexes_are_rejected_on_object_paths(self):
        for obj in (
            "github", "github.event", "github.head_ref", "needs", "needs.inspect", "needs.inspect.outputs",
            "steps", "steps.x", "steps.x.outputs", "env", "inputs", "matrix", "vars",
        ):
            with self.subTest(obj=obj):
                violations = self._check_expression(f"{obj}[0]", "job-env")
                self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-PATH"])

    def test_integer_indexes_preserve_secret_scope_and_privilege_checks(self):
        for expr in ("secrets[0]", "secrets['KEY'][0]", "secrets.GITHUB_TOKEN[0]"):
            for location, write, expected in (
                ("workflow-env", False, ["WF-SECRETS"]),
                ("job-env", False, ["WF-SECRETS"]),
                ("job-env", True, ["WF-SECRETS", "WF-SECRET-WRITE"]),
            ):
                with self.subTest(expr=expr, location=location, write=write):
                    violations = self._check_expression(expr, location, write=write)
                    self.assertEqual([v.rule_id for v in violations], expected)

    def test_unresolved_secret_paths_are_rejected(self):
        for expr in ("secrets[format('KEY')]", "secrets[env.X]", "secrets.*", "toJSON(secrets)", "secrets"):
            for location, write, expected in (
                ("workflow-env", False, ["WF-SECRETS"]),
                ("job-env", False, ["WF-SECRETS"]),
                ("job-env", True, ["WF-SECRETS", "WF-SECRET-WRITE"]),
            ):
                with self.subTest(expr=expr, location=location, write=write):
                    violations = self._check_expression(expr, location, write=write, allowed_secrets=("KEY",))
                    self.assertEqual([v.rule_id for v in violations], expected)
                    message = "whole secrets context" if expr in ("toJSON(secrets)", "secrets") else "cannot resolve"
                    self.assertIn(message, violations[0].message)

    def test_unresolved_context_paths_are_rejected_in_run_and_env(self):
        for expr in ("github[inputs.k]", "steps[matrix.id].outputs.x", "github.event.items.*.name", "needs[0]"):
            for location in ("run", "job-env"):
                with self.subTest(expr=expr, location=location):
                    violations = self._check_expression(expr, location)
                    expected = ["WF-EXPR-PATH"]
                    if expr == "github[inputs.k]" and location == "run":
                        expected.append("WF-EXPR-IN-RUN")
                    self.assertEqual([v.rule_id for v in violations], expected)
                    self.assertIn("cannot resolve", violations[0].message)

    def test_step_only_contexts_are_rejected_in_workflow_and_job_env(self):
        # GitHub refuses to parse the workflow when these contexts appear in workflow or job env.
        for expr in ("runner.temp", "runner.os", "format('{0}/x', runner.temp)"):
            for location in ("workflow-env", "job-env"):
                with self.subTest(expr=expr, location=location):
                    violations = self._check_expression(expr, location)
                    self.assertEqual([v.rule_id for v in violations], ["WF-CONTEXT"])
                    self.assertIn("not available", violations[0].message)
        for location in ("step-env", "run"):
            with self.subTest(location=location):
                self.assertEqual(self._check_expression("runner.temp", location), [])

    def test_expression_paths_skip_string_literals_and_find_nested_references(self):
        self.assertEqual(self._check_expression("format('it''s secrets.KEY and github.event.title')", "run"), [])
        violations = self._check_expression("format('value: {0}', GitHub [ 'event' ].title)", "run")
        self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-IN-RUN"])
        violations = self._check_expression("secrets[env.KEY]", "if")
        self.assertEqual([v.rule_id for v in violations], ["WF-SECRETS"])

    def test_real_repo_workflows_pass_cli(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(check_workflows(DEFAULT_WORKFLOWS_DIR, DEFAULT_POLICY_FILE), [])

    def test_compliant_fixtures_pass(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--workflows",
                str(COMPLIANT_DIR),
                "--policy",
                str(COMPLIANT_DIR / "workflow-policy.json"),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_invalid_fixtures_trigger_expected_rules(self):
        cases = [
            (
                "rule01-forbidden-trigger.yml",
                {"check": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-TRIGGER",
            ),
            (
                "rule02-write-all.yml",
                {"check": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-PERMISSIONS",
            ),
            (
                "rule03-unlisted-secret.yml",
                {"draft": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-SECRETS",
            ),
            (
                "rule04-secret-with-write.yml",
                {"publish": {"permissions": {"contents": "write"}, "secrets": ["ANTHROPIC_API_KEY"], "external_repo": None}},
                "WF-SECRET-WRITE",
            ),
            (
                "rule05-privileged-pull-request.yml",
                {"publish": {"permissions": {"contents": "write"}, "secrets": [], "external_repo": None}},
                "WF-PRIV-TRIGGER",
            ),
            (
                "rule06-external-repo.yml",
                {"publish": {"permissions": {"contents": "write"}, "secrets": [], "external_repo": None}},
                "WF-EXTERNAL-REPO",
            ),
            (
                "rule07-unpinned-uses.yml",
                {"check": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-USES",
            ),
            (
                "rule08-expr-in-run.yml",
                {"check": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-EXPR-IN-RUN",
            ),
            (
                "rule09-schedule-guards.yml",
                {"check": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-CONCURRENCY",
            ),
            (
                "rule09-schedule-guards.yml",
                {"check": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                "WF-TIMEOUT",
            ),
            (
                "rule10-continue-on-error.yml",
                {"publish": {"permissions": {"contents": "write"}, "secrets": [], "external_repo": None}},
                "WF-CONTINUE-ON-ERROR",
            ),
        ]
        for filename, jobs_policy, expected_rule in cases:
            with self.subTest(filename=filename, expected_rule=expected_rule), tempfile.TemporaryDirectory() as tmp:
                wf_dir, policy_path = _write_case(
                    Path(tmp),
                    filename,
                    (INVALID_DIR / filename).read_text(encoding="utf-8"),
                    jobs_policy,
                )
                proc = subprocess.run(
                    [sys.executable, str(SCRIPT), "--workflows", str(wf_dir), "--policy", str(policy_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                lines = proc.stdout.strip().splitlines()
                self.assertTrue(
                    any(line.startswith(f"{filename}:") and f": {expected_rule}: " in line for line in lines),
                    f"Expected {expected_rule} in {lines}",
                )

    def test_policy_missing_and_extra_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            wf_dir, policy_path = _write_case(
                Path(tmp),
                "wf.yml",
                "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    permissions:\n      contents: read\n    steps:\n      - uses: actions/checkout@v4\n",
                {
                    "extra_job": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None},
                },
            )
            (wf_dir / "unlisted.yml").write_text(
                "on: push\njobs:\n  b:\n    runs-on: ubuntu-latest\n    permissions:\n      contents: read\n    steps:\n      - uses: actions/checkout@v4\n",
                encoding="utf-8",
            )
            policy = json.loads(policy_path.read_text(encoding="utf-8"))
            policy["workflows"]["ghost.yml"] = {
                "jobs": {"x": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}}
            }
            policy_path.write_text(json.dumps(policy), encoding="utf-8")

            rules = [v.format() for v in check_workflows(wf_dir, policy_path)]
            self.assertTrue(any("wf.yml:a: WF-POLICY:" in r for r in rules), rules)
            self.assertTrue(any("wf.yml:extra_job: WF-POLICY:" in r for r in rules), rules)
            self.assertTrue(any("unlisted.yml:workflow: WF-POLICY:" in r for r in rules), rules)
            self.assertTrue(any("ghost.yml:workflow: WF-POLICY:" in r for r in rules), rules)

    def test_rule1_trigger_forms_and_forbidden_triggers(self):
        for trigger in ("pull_request_target", "workflow_run", "repository_dispatch"):
            for form_name, on_block in (
                ("string", f"on: {trigger}"),
                ("list", f"on: [push, {trigger}]"),
                ("map", f"'on':\n  {trigger}: {{}}"),
            ):
                with self.subTest(trigger=trigger, form=form_name), tempfile.TemporaryDirectory() as tmp:
                    wf = f"{on_block}\njobs:\n  j:\n    runs-on: ubuntu-latest\n    permissions:\n      contents: read\n    steps:\n      - uses: actions/checkout@v4\n"
                    wf_dir, policy_path = _write_case(
                        Path(tmp), "t.yml", wf,
                        {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                    )
                    violations = check_workflows(wf_dir, policy_path)
                    self.assertEqual([v.rule_id for v in violations], ["WF-TRIGGER"])

    def test_rule2_permissions_inheritance_read_all_missing_and_mismatch(self):
        base_job = "    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
        with tempfile.TemporaryDirectory() as tmp:
            # Inherited workflow-level permissions passes when matching policy
            wf = f"on: push\npermissions:\n  contents: read\njobs:\n  j:\n{base_job}"
            wf_dir, policy_path = _write_case(
                Path(tmp), "ok.yml", wf,
                {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
            )
            self.assertEqual(check_workflows(wf_dir, policy_path), [])

        for bad_perm in ("permissions: read-all\n", ""):
            with self.subTest(bad_perm=bad_perm), tempfile.TemporaryDirectory() as tmp:
                wf = f"on: push\n{bad_perm}jobs:\n  j:\n{base_job}"
                wf_dir, policy_path = _write_case(
                    Path(tmp), "bad.yml", wf,
                    {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                )
                violations = check_workflows(wf_dir, policy_path)
                self.assertTrue(any(v.rule_id == "WF-PERMISSIONS" for v in violations), violations)

        with tempfile.TemporaryDirectory() as tmp:
            wf = f"on: push\njobs:\n  j:\n    permissions:\n      contents: read\n      issues: read\n{base_job}"
            wf_dir, policy_path = _write_case(
                Path(tmp), "mismatch.yml", wf,
                {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
            )
            violations = check_workflows(wf_dir, policy_path)
            self.assertEqual([v.rule_id for v in violations], ["WF-PERMISSIONS"])

    def test_rule3_secrets_in_env_with_run_and_inherit(self):
        # Secret in `with` not listed in policy fails; secrets.GITHUB_TOKEN and github.token pass.
        with tempfile.TemporaryDirectory() as tmp:
            wf = (
                "on: workflow_dispatch\n"
                "jobs:\n"
                "  j:\n"
                "    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 5\n"
                "    permissions:\n"
                "      contents: read\n"
                "    steps:\n"
                "      - uses: actions/checkout@v4\n"
                "        with:\n"
                "          token: ${{ secrets.UNLISTED_PAT }}\n"
                "      - env:\n"
                "          ALLOWED: ${{ secrets.ALLOWED_KEY }}\n"
                "          TOK1: ${{ secrets.GITHUB_TOKEN }}\n"
                "          TOK2: ${{ github.token }}\n"
                "        run: echo ok\n"
            )
            wf_dir, policy_path = _write_case(
                Path(tmp), "s.yml", wf,
                {"j": {"permissions": {"contents": "read"}, "secrets": ["ALLOWED_KEY"], "external_repo": None}},
            )
            violations = check_workflows(wf_dir, policy_path)
            self.assertEqual(len(violations), 1)
            self.assertEqual(violations[0].rule_id, "WF-SECRETS")
            self.assertIn("UNLISTED_PAT", violations[0].message)

        # secrets: inherit fails
        with tempfile.TemporaryDirectory() as tmp:
            wf = (
                "on: workflow_dispatch\n"
                "jobs:\n"
                "  call:\n"
                "    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 5\n"
                "    permissions:\n"
                "      contents: read\n"
                "    secrets: inherit\n"
                "    steps:\n"
                "      - run: echo hi\n"
            )
            wf_dir, policy_path = _write_case(
                Path(tmp), "inherit.yml", wf,
                {"call": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
            )
            violations = check_workflows(wf_dir, policy_path)
            self.assertTrue(any(v.rule_id == "WF-SECRETS" and "inherit" in v.message for v in violations), violations)

    def test_rule5_and_10_pull_request_write_emits_one_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            wf = (
                "on:\n  pull_request:\njobs:\n  j:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n"
                "    permissions:\n      contents: write\n    steps:\n      - uses: actions/checkout@v4\n"
            )
            wf_dir, policy_path = _write_case(
                Path(tmp), "pr.yml", wf,
                {"j": {"permissions": {"contents": "write"}, "secrets": [], "external_repo": None}},
            )
            violations = check_workflows(wf_dir, policy_path)
            self.assertEqual(len(violations), 1)
            self.assertEqual(violations[0].rule_id, "WF-PRIV-TRIGGER")

    def test_rule6_external_repo_variants(self):
        # Allowed external repo must have persist-credentials: false and contents: read and no secrets
        with tempfile.TemporaryDirectory() as tmp:
            wf = (
                "on: workflow_dispatch\n"
                "jobs:\n"
                "  inspect:\n"
                "    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 10\n"
                "    permissions:\n"
                "      contents: read\n"
                "    steps:\n"
                "      - uses: actions/checkout@v4\n"
                "        with:\n"
                "          repository: hjung3113/analytics-platform\n"
            )
            wf_dir, policy_path = _write_case(
                Path(tmp), "ext.yml", wf,
                {"inspect": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": "hjung3113/analytics-platform"}},
            )
            violations = check_workflows(wf_dir, policy_path)
            self.assertEqual([v.rule_id for v in violations], ["WF-EXTERNAL-REPO"])

        # Run commands referencing external repo
        for cmd in (
            "git fetch https://github.com/other/repo.git main",
            "git ls-remote other/repo",
            "curl -s https://api.github.com/repos/other/repo/commits",
            "wget https://raw.githubusercontent.com/other/repo/main/README.md",
            "gh api repos/other/repo/pulls",
            "gh repo clone other/repo",
        ):
            with self.subTest(cmd=cmd), tempfile.TemporaryDirectory() as tmp:
                wf = (
                    "on: workflow_dispatch\n"
                    "jobs:\n"
                    "  pub:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    timeout-minutes: 10\n"
                    "    permissions:\n"
                    "      contents: write\n"
                    "    steps:\n"
                    f"      - run: {cmd}\n"
                )
                wf_dir, policy_path = _write_case(
                    Path(tmp), "cmd.yml", wf,
                    {"pub": {"permissions": {"contents": "write"}, "secrets": [], "external_repo": None}},
                )
                violations = check_workflows(wf_dir, policy_path)
                self.assertEqual([v.rule_id for v in violations], ["WF-EXTERNAL-REPO"])

    def test_rule7_uses_rules(self):
        sha = "a" * 40
        good_wf = (
            "on: push\n"
            "jobs:\n"
            "  ok:\n"
            "    runs-on: ubuntu-latest\n"
            "    permissions:\n"
            "      contents: read\n"
            "    steps:\n"
            "      - uses: actions/checkout@v4\n"
            f"      - uses: third-party/action@{sha}\n"
            "      - uses: ./local/action\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            wf_dir, policy_path = _write_case(
                Path(tmp), "ok.yml", good_wf,
                {"ok": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
            )
            self.assertEqual(check_workflows(wf_dir, policy_path), [])

        for bad_job in (
            "    uses: org/repo/.github/workflows/ci.yml@" + sha + "\n",
            "    steps:\n      - uses: docker://alpine:3.20\n",
            "    steps:\n      - uses: actions/checkout@main\n",
        ):
            with self.subTest(bad_job=bad_job), tempfile.TemporaryDirectory() as tmp:
                wf = (
                    "on: push\n"
                    "jobs:\n"
                    "  j:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    permissions:\n"
                    "      contents: read\n"
                    + bad_job
                )
                wf_dir, policy_path = _write_case(
                    Path(tmp), "bad.yml", wf,
                    {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                )
                violations = check_workflows(wf_dir, policy_path)
                self.assertTrue(any(v.rule_id == "WF-USES" for v in violations), violations)

    def test_rule8_untrusted_expressions_and_env_passthrough(self):
        for expr in (
            "${{ github.event.issue.title }}",
            "${{ inputs.branch }}",
            "${{ github.head_ref }}",
            "${{ github.ref_name }}",
            "${{ steps.meta.outputs.val }}",
            "${{ needs.prep.outputs.sha }}",
        ):
            with self.subTest(expr=expr), tempfile.TemporaryDirectory() as tmp:
                bad_wf = (
                    "on: pull_request\n"
                    "jobs:\n"
                    "  j:\n"
                    "    runs-on: ubuntu-latest\n"
                    "    permissions:\n"
                    "      contents: read\n"
                    "    steps:\n"
                    f'      - run: echo "{expr}"\n'
                )
                wf_dir, policy_path = _write_case(
                    Path(tmp), "bad.yml", bad_wf,
                    {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
                )
                violations = check_workflows(wf_dir, policy_path)
                self.assertEqual([v.rule_id for v in violations], ["WF-EXPR-IN-RUN"])

        with tempfile.TemporaryDirectory() as tmp:
            ok_wf = (
                "on: pull_request\n"
                "jobs:\n"
                "  j:\n"
                "    runs-on: ubuntu-latest\n"
                "    permissions:\n"
                "      contents: read\n"
                "    steps:\n"
                "      - env:\n"
                "          TITLE: ${{ github.event.pull_request.title }}\n"
                '        run: echo "$TITLE"\n'
            )
            wf_dir, policy_path = _write_case(
                Path(tmp), "ok.yml", ok_wf,
                {"j": {"permissions": {"contents": "read"}, "secrets": [], "external_repo": None}},
            )
            self.assertEqual(check_workflows(wf_dir, policy_path), [])

    def test_rule10_job_level_continue_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            wf = (
                "on: workflow_dispatch\n"
                "jobs:\n"
                "  pub:\n"
                "    runs-on: ubuntu-latest\n"
                "    timeout-minutes: 10\n"
                "    continue-on-error: true\n"
                "    permissions:\n"
                "      contents: write\n"
                "    steps:\n"
                "      - uses: actions/checkout@v4\n"
            )
            wf_dir, policy_path = _write_case(
                Path(tmp), "coe.yml", wf,
                {"pub": {"permissions": {"contents": "write"}, "secrets": [], "external_repo": None}},
            )
            violations = check_workflows(wf_dir, policy_path)
            self.assertEqual([v.rule_id for v in violations], ["WF-CONTINUE-ON-ERROR"])

    def test_unparseable_yaml_and_invalid_policy_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wf_dir = tmp_path / "workflows"
            wf_dir.mkdir()
            shutil.copy(INVALID_DIR / "unparseable.yml", wf_dir / "unparseable.yml")
            policy_path = tmp_path / "policy.json"
            policy_path.write_text(json.dumps({"workflows": {}}), encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--workflows", str(wf_dir), "--policy", str(policy_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

            # Invalid policy schema also exits 2
            policy_path.write_text(json.dumps({"wrong_key": {}}), encoding="utf-8")
            with self.assertRaises(PolicyError):
                check_workflows(wf_dir, policy_path)


if __name__ == "__main__":
    unittest.main()
