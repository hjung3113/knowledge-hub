#!/usr/bin/env python3
"""Offline least-privilege and security policy checker for GitHub Actions workflows."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORKFLOWS_DIR = ROOT / ".github" / "workflows"
DEFAULT_POLICY_FILE = ROOT / ".github" / "workflow-policy.json"

PERMISSION_SCOPES = (
    "actions",
    "artifact-metadata",
    "attestations",
    "checks",
    "contents",
    "deployments",
    "discussions",
    "id-token",
    "issues",
    "models",
    "packages",
    "pages",
    "pull-requests",
    "repository-projects",
    "security-events",
    "statuses",
)

POLICY_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "GitHub Actions Workflow Least-Privilege Policy",
    "type": "object",
    "additionalProperties": False,
    "required": ["workflows"],
    "properties": {
        "workflows": {
            "type": "object",
            "propertyNames": {"pattern": r"^[A-Za-z0-9._-]+\.(?:yml|yaml)$"},
            "additionalProperties": {
                "type": "object",
                "additionalProperties": False,
                "required": ["jobs"],
                "properties": {
                    "jobs": {
                        "type": "object",
                        "minProperties": 1,
                        "propertyNames": {"pattern": r"^[A-Za-z_][A-Za-z0-9_-]*$"},
                        "additionalProperties": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["permissions", "secrets", "external_repo"],
                            "properties": {
                                "permissions": {
                                    "type": "object",
                                    "propertyNames": {"enum": list(PERMISSION_SCOPES)},
                                    "additionalProperties": {
                                        "type": "string",
                                        "enum": ["read", "write", "none"],
                                    },
                                },
                                "secrets": {
                                    "type": "array",
                                    "uniqueItems": True,
                                    "items": {
                                        "type": "string",
                                        "pattern": r"^[A-Za-z_][A-Za-z0-9_]*$",
                                    },
                                },
                                "external_repo": {
                                    "type": ["string", "null"],
                                    "pattern": r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$",
                                },
                            },
                        },
                    }
                },
            },
        }
    },
}

FORBIDDEN_TRIGGERS = frozenset({"pull_request_target", "workflow_run", "repository_dispatch"})
PRIVILEGED_ALLOWED_TRIGGERS = frozenset({"schedule", "workflow_dispatch"})
GITHUB_OWNED_OWNERS = frozenset({"actions", "github"})

SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
VERSION_TAG_RE = re.compile(r"^v[0-9]+(?:\.[0-9]+)*(?:-[0-9A-Za-z.-]+)?$")

EXPR_STRING = r"(?>'(?:[^']|'')*'|" r'"(?:[^"]|"")*")'
EXPR_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
EXPR_NAME_RE = re.compile(EXPR_NAME)
EXPR_BLOCK_RE = re.compile(rf"""\$\{{\{{((?:{EXPR_STRING}|(?!\}}\}})[^'"])*)\}}\}}""")
EXPR_STRING_RE = re.compile(EXPR_STRING)
EXPR_INTEGER_RE = re.compile(r"[0-9]+")
EXPR_TOKEN_RE = re.compile(rf"{EXPR_STRING}|{EXPR_NAME}|{EXPR_INTEGER_RE.pattern}|[^\s]")

THIS_REPO_EXPR_RE = re.compile(r"^\$\{\{\s*github\.repository\s*\}\}$")
THIS_REPO_VAR_RE = re.compile(r"^(?:\$\{\{\s*github\.repository\s*\}\}|\$\{?GITHUB_REPOSITORY\}?)$")

LINE_CONTINUATION_RE = re.compile(r"\\\r?\n")
SHELL_SEGMENT_RE = re.compile(r"(?:\r?\n|;|&&|\|\||\|)")
URL_RE = re.compile(r"https?://[^\s'\"`<>()]+")
SSH_GIT_RE = re.compile(r"\bgit@[A-Za-z0-9._-]+:([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?(?:\s|$|['\"])")
GITHUB_URL_REPO_RE = re.compile(
    r"https?://(?:(?:www\.)?github\.com|api\.github\.com/repos|raw\.githubusercontent\.com)/"
    r"([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?(?:/|$|\?|#|\s|['\"])"
)
OWNER_REPO_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_./:-])([A-Za-z0-9._-]+/[A-Za-z0-9._-]+?)(?:\.git)?(?=$|[\s'\"#?])")

GIT_REMOTE_CMD_RE = re.compile(r"\bgit\b[^;\n|&]*\b(clone|fetch|ls-remote)\b(.*)$")
CURL_WGET_CMD_RE = re.compile(r"\b(curl|wget)\b(.*)$")
GH_API_CMD_RE = re.compile(r"\bgh\s+api\b(.*)$")
GH_REPO_CMD_RE = re.compile(r"\bgh\s+repo\b(.*)$")


@dataclass(frozen=True)
class Violation:
    file: str
    target: str
    rule_id: str
    message: str

    def format(self) -> str:
        return f"{self.file}:{self.target}: {self.rule_id}: {self.message}"


class PolicyError(Exception):
    """Raised when policy or workflow inputs cannot be parsed or validated."""


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """YAML SafeLoader that rejects duplicate mapping keys."""


def _construct_unique_mapping(loader: _UniqueKeySafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            hash(key)
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"unhashable key: {key!r}",
                key_node.start_mark,
            ) from exc
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key: {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-JSON numeric constant: {value}")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        _reject_json_constant(value)
    return number


def _unique_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON property")
    return result


def load_policy(policy_path: Path) -> dict[str, Any]:
    """Load and schema-validate the workflow policy JSON file."""
    if not policy_path.is_file():
        raise PolicyError(f"policy file does not exist: {policy_path}")
    try:
        raw = policy_path.read_text(encoding="utf-8")
        policy = json.loads(
            raw,
            parse_constant=_reject_json_constant,
            parse_float=_finite_float,
            object_pairs_hook=_unique_json_keys,
        )
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise PolicyError(f"could not parse policy JSON {policy_path}: {exc}") from exc

    try:
        Draft202012Validator.check_schema(POLICY_SCHEMA)
        validator = Draft202012Validator(POLICY_SCHEMA)
        errors = sorted(validator.iter_errors(policy), key=lambda err: list(err.path))
    except SchemaError as exc:
        raise PolicyError(f"invalid embedded policy schema: {exc}") from exc

    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.path) or "<root>"
        raise PolicyError(f"policy schema violation at {location}: {first.message}")

    return policy


def load_workflow_yaml(path: Path) -> dict[Any, Any]:
    """Parse a workflow YAML file strictly as a top-level mapping."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PolicyError(f"could not read workflow file {path}: {exc}") from exc

    try:
        data = yaml.load(text, Loader=_UniqueKeySafeLoader)
    except yaml.YAMLError as exc:
        raise PolicyError(f"YAML parse error in {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise PolicyError(f"invalid workflow YAML in {path}: top-level document must be a mapping")
    return data


def _extract_triggers(workflow: dict[Any, Any], filename: str, violations: list[Violation]) -> list[str]:
    has_str_on = "on" in workflow
    has_bool_on = True in workflow
    if has_str_on and has_bool_on:
        violations.append(
            Violation(filename, "workflow", "WF-TRIGGER", "workflow defines both 'on' and boolean true trigger keys")
        )
        return []
    if not has_str_on and not has_bool_on:
        violations.append(Violation(filename, "workflow", "WF-TRIGGER", "missing 'on' trigger definition"))
        return []

    raw_on = workflow["on"] if has_str_on else workflow[True]
    triggers: list[str] = []
    if isinstance(raw_on, str):
        if raw_on.strip():
            triggers.append(raw_on.strip())
    elif isinstance(raw_on, list):
        for item in raw_on:
            if not isinstance(item, str) or not item.strip():
                violations.append(
                    Violation(filename, "workflow", "WF-TRIGGER", f"invalid trigger entry in 'on' list: {item!r}")
                )
            else:
                triggers.append(item.strip())
    elif isinstance(raw_on, dict):
        for key in raw_on:
            if not isinstance(key, str) or not key.strip():
                violations.append(
                    Violation(filename, "workflow", "WF-TRIGGER", f"invalid trigger key in 'on' mapping: {key!r}")
                )
            else:
                triggers.append(key.strip())
    else:
        violations.append(
            Violation(filename, "workflow", "WF-TRIGGER", f"unsupported 'on' value type: {type(raw_on).__name__}")
        )
        return []

    if not triggers:
        violations.append(Violation(filename, "workflow", "WF-TRIGGER", "'on' defines no triggers"))
        return []

    seen: set[str] = set()
    unique_triggers: list[str] = []
    for trig in triggers:
        if trig not in seen:
            seen.add(trig)
            unique_triggers.append(trig)
            if trig in FORBIDDEN_TRIGGERS:
                violations.append(
                    Violation(filename, "workflow", "WF-TRIGGER", f"forbidden trigger '{trig}'")
                )
    return unique_triggers


def _validate_permissions_map(value: Any) -> tuple[dict[str, str] | None, str | None]:
    if value in ("write-all", "read-all"):
        return None, f"shorthand permissions '{value}' is forbidden; use an explicit map"
    if not isinstance(value, dict):
        return None, f"permissions must be an explicit map, got {type(value).__name__}"
    cleaned: dict[str, str] = {}
    for scope, level in value.items():
        if not isinstance(scope, str) or scope not in PERMISSION_SCOPES:
            return None, f"unknown permission scope {scope!r}"
        if level not in ("read", "write", "none"):
            return None, f"invalid permission level {level!r} for scope '{scope}'"
        cleaned[scope] = level
    return cleaned, None


def _iter_strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _iter_strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _iter_strings(item)


def _coerces_to_number(key: str) -> bool:
    # GitHub converts a string index to a number: empty text is 0, and decimal, exponent and 0x/0o forms parse.
    text = key.strip()
    if not text:
        return True
    for parse in (float, lambda value: int(value, 0)):
        try:
            parse(text)
            return True
        except ValueError:
            pass
    return False


def _expression_paths(expression: str) -> Iterator[tuple[tuple[str, ...], bool]]:
    """Yield normalized context paths and whether each path has an unresolved selector."""
    tokens = EXPR_TOKEN_RE.findall(expression)
    for index, root in enumerate(tokens):
        if not EXPR_NAME_RE.fullmatch(root) or (index and tokens[index - 1] == "."):
            continue
        cursor = index + 1
        if tokens[cursor:cursor + 1] == ["("]:
            continue  # Function name. The arguments are still scanned for context references.

        segments = [root.lower()]
        unresolved = False
        while cursor < len(tokens):
            selector = tokens[cursor]
            key = tokens[cursor + 1] if cursor + 1 < len(tokens) else ""
            if selector == "." and EXPR_NAME_RE.fullmatch(key):
                segments.append(key.lower())
                cursor += 2
            elif selector == "[" and tokens[cursor + 2:cursor + 3] == ["]"]:
                # Only the webhook payload below `github.event.<property>` holds arrays. The contexts and their
                # fixed levels (`needs.<job>`, `steps.<id>.outputs`, `secrets`, ...) are objects, so an integer
                # there does not name a value.
                in_payload = segments[:2] == ["github", "event"] and len(segments) > 2
                name = None
                if EXPR_STRING_RE.fullmatch(key):
                    quote = key[0]
                    name = key[1:-1].replace(quote * 2, quote).lower()
                if in_payload and EXPR_INTEGER_RE.fullmatch(key):
                    segments.append(f"[{int(key)}]")
                elif name is not None and not (in_payload and _coerces_to_number(name)):
                    segments.append(name)
                else:
                    # In the payload a quoted number would read the same element as the integer index.
                    unresolved = True
                    break
                cursor += 3
            else:
                unresolved = selector == "[" or (selector == "." and key == "*")
                break
        yield tuple(segments), unresolved


def _embedded_expression_paths(text: str) -> Iterator[tuple[tuple[str, ...], bool]]:
    for block in EXPR_BLOCK_RE.finditer(text):
        yield from _expression_paths(block.group(1))


def _job_conditions(job: dict[Any, Any]) -> Iterator[Any]:
    # GitHub also evaluates job and step conditions without expression delimiters.
    yield job.get("if")
    steps = job.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if isinstance(step, dict):
                yield step.get("if")


def _check_context_paths(
    obj: dict[Any, Any], filename: str, target: str, violations: list[Violation], *, job_scope: bool = False,
) -> tuple[set[str], bool]:
    paths = {path for text in _iter_strings(obj) for path in _embedded_expression_paths(text)}
    if job_scope:
        for condition in _job_conditions(obj):
            if isinstance(condition, str) and "${{" not in condition:
                paths.update(_expression_paths(condition))

    declared: set[str] = set()
    unresolved_secret = False
    for path, unresolved in sorted(paths):
        root = path[0]
        if unresolved:
            rule = "WF-SECRETS" if root == "secrets" else "WF-EXPR-PATH"
            violations.append(Violation(
                filename, target, rule,
                f"cannot resolve selector in '{root}' context; use a property name, a quoted literal object key, "
                "or an unsigned decimal index below 'github.event.<property>'",
            ))
            unresolved_secret |= root == "secrets"
        elif path == ("secrets",):
            violations.append(Violation(filename, target, "WF-SECRETS", "referencing the whole secrets context is forbidden"))
            unresolved_secret = True
        elif root == "secrets" and path[1] != "github_token":
            declared.add(path[1].upper())
    return declared, unresolved_secret


# `runner` exists only once a job runs on a runner. In workflow or job `env` it makes the whole workflow
# unparsable (HTTP 422 on dispatch), which no other rule here would notice. `steps`, `job` and `env` are
# equally unavailable there but are not checked yet (existing synthetic fixtures place them in job env).
STEP_ONLY_CONTEXTS = frozenset({"runner"})


def _check_env_contexts(env: Any, filename: str, target: str, scope: str, violations: list[Violation]) -> None:
    roots = {path[0] for text in _iter_strings(env) for path, _ in _embedded_expression_paths(text)}
    for root in sorted(roots & STEP_ONLY_CONTEXTS):
        violations.append(Violation(
            filename, target, "WF-CONTEXT",
            f"'{root}' context is not available in {scope}-level env; set it in a step's env instead",
        ))


def _is_continue_on_error_enabled(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, str) and value.strip().lower() == "false":
        return False
    return True


def _is_this_repo_token(token: str) -> bool:
    return bool(THIS_REPO_VAR_RE.fullmatch(token.strip()))


def _normalize_repo_name(repo: str) -> str:
    return repo.removesuffix(".git").lower()


def _check_run_external_repo(
    run_text: str,
    allowed_external_repo: str | None,
    filename: str,
    job_id: str,
    violations: list[Violation],
) -> None:
    joined = LINE_CONTINUATION_RE.sub(" ", run_text)
    allowed_norm = _normalize_repo_name(allowed_external_repo) if allowed_external_repo else None

    def flag_if_disallowed_repo(cmd: str, candidate: str) -> None:
        if _is_this_repo_token(candidate):
            return
        cand_norm = _normalize_repo_name(candidate)
        if allowed_norm is not None and cand_norm == allowed_norm:
            return
        violations.append(
            Violation(
                filename,
                job_id,
                "WF-EXTERNAL-REPO",
                f"run command '{cmd}' references external repository '{candidate}'",
            )
        )

    for raw_segment in SHELL_SEGMENT_RE.split(joined):
        segment = raw_segment.strip()
        if not segment or segment.startswith("#"):
            continue

        if m := GIT_REMOTE_CMD_RE.search(segment):
            subcmd, args = m.group(1), m.group(2)
            matched_specific = False
            for url_match in GITHUB_URL_REPO_RE.finditer(args):
                matched_specific = True
                flag_if_disallowed_repo(f"git {subcmd}", url_match.group(1))
            for ssh_match in SSH_GIT_RE.finditer(args):
                matched_specific = True
                flag_if_disallowed_repo(f"git {subcmd}", ssh_match.group(1))
            if not matched_specific:
                if url_match := URL_RE.search(args):
                    url = url_match.group(0)
                    if not (
                        ("${{" in url and "github.repository" in url)
                        or "$GITHUB_REPOSITORY" in url
                        or "${GITHUB_REPOSITORY}" in url
                        or (allowed_norm is not None and allowed_norm in url.lower())
                    ):
                        violations.append(
                            Violation(
                                filename,
                                job_id,
                                "WF-EXTERNAL-REPO",
                                f"run command 'git {subcmd}' references external URL '{url}'",
                            )
                        )
                else:
                    for tok_match in OWNER_REPO_TOKEN_RE.finditer(args):
                        tok = tok_match.group(1)
                        prefix = tok.split("/", 1)[0]
                        if prefix in {"origin", "upstream", "refs", "heads", "tags", "remotes"}:
                            continue
                        flag_if_disallowed_repo(f"git {subcmd}", tok)

        if m := CURL_WGET_CMD_RE.search(segment):
            cmd, args = m.group(1), m.group(2)
            matched_repo = False
            for url_match in GITHUB_URL_REPO_RE.finditer(args):
                matched_repo = True
                flag_if_disallowed_repo(cmd, url_match.group(1))
            if not matched_repo:
                for url_match in URL_RE.finditer(args):
                    url = url_match.group(0)
                    if (
                        ("${{" in url and "github.repository" in url)
                        or "$GITHUB_REPOSITORY" in url
                        or "${GITHUB_REPOSITORY}" in url
                        or (allowed_norm is not None and allowed_norm in url.lower())
                    ):
                        continue
                    violations.append(
                        Violation(
                            filename,
                            job_id,
                            "WF-EXTERNAL-REPO",
                            f"run command '{cmd}' fetches external URL '{url}'",
                        )
                    )

        if m := GH_API_CMD_RE.search(segment):
            args = m.group(1)
            for repo_match in re.finditer(r"\brepos/([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)", args):
                flag_if_disallowed_repo("gh api", repo_match.group(1))
            for url_match in GITHUB_URL_REPO_RE.finditer(args):
                flag_if_disallowed_repo("gh api", url_match.group(1))
            if re.search(r"(?:^|\s)/?(?:graphql|orgs/|users/)\S*", args):
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-EXTERNAL-REPO",
                        "run command 'gh api' uses broad/external endpoint outside current repo",
                    )
                )

        if m := GH_REPO_CMD_RE.search(segment):
            args = m.group(1)
            for url_match in GITHUB_URL_REPO_RE.finditer(args):
                flag_if_disallowed_repo("gh repo", url_match.group(1))
            for tok_match in OWNER_REPO_TOKEN_RE.finditer(args):
                flag_if_disallowed_repo("gh repo", tok_match.group(1))


def _check_uses_ref(ref: Any, filename: str, job_id: str, violations: list[Violation]) -> None:
    if not isinstance(ref, str) or not ref.strip():
        violations.append(Violation(filename, job_id, "WF-USES", f"invalid step 'uses' value: {ref!r}"))
        return
    ref = ref.strip()
    if ref.startswith("docker://"):
        violations.append(Violation(filename, job_id, "WF-USES", f"docker:// action reference is forbidden: {ref}"))
        return
    if ref.startswith("./"):
        if ".." in Path(ref).parts:
            violations.append(Violation(filename, job_id, "WF-USES", f"local action path may not traverse '..': {ref}"))
        return
    if "@" not in ref:
        violations.append(Violation(filename, job_id, "WF-USES", f"action reference must include '@<ref>': {ref}"))
        return

    action, version = ref.rsplit("@", 1)
    if "/" not in action or not version:
        violations.append(Violation(filename, job_id, "WF-USES", f"malformed action reference: {ref}"))
        return

    owner = action.split("/", 1)[0].lower()
    if SHA40_RE.fullmatch(version):
        return
    if owner in GITHUB_OWNED_OWNERS:
        if not VERSION_TAG_RE.fullmatch(version):
            violations.append(
                Violation(
                    filename,
                    job_id,
                    "WF-USES",
                    f"GitHub-owned action '{ref}' must use a version tag (e.g. v4) or 40-hex SHA",
                )
            )
    else:
        violations.append(
            Violation(
                filename,
                job_id,
                "WF-USES",
                f"third-party action '{ref}' must be pinned to a full 40-hex commit SHA",
            )
        )


def _check_untrusted_run_exprs(run_text: str, filename: str, job_id: str, violations: list[Violation]) -> None:
    labels: set[str] = set()
    for path, unresolved in _embedded_expression_paths(run_text):
        if unresolved:
            continue  # The scope-wide path check already rejects this selector.
        if path[0] == "github" and path[1:2] in (("event",), ("head_ref",), ("ref_name",)):
            labels.add(".".join(path[:2]))
        elif path[0] == "inputs":
            labels.add("inputs")
        elif path[0] in ("steps", "needs") and path[2:3] == ("outputs",):
            labels.add(f"{path[0]}.*.outputs")
    for label in sorted(labels):
        violations.append(Violation(
            filename, job_id, "WF-EXPR-IN-RUN",
            f"untrusted expression '{label}' used directly in 'run'; pass it through 'env:'",
        ))


def check_workflow(
    workflow_path: Path,
    workflow: dict[Any, Any],
    policy_workflows: dict[str, Any],
    filename: str,
) -> list[Violation]:
    """Check one parsed workflow mapping against all rules and its policy entry."""
    violations: list[Violation] = []
    triggers = _extract_triggers(workflow, filename, violations)

    wf_policy = policy_workflows.get(filename)
    if wf_policy is None:
        violations.append(Violation(filename, "workflow", "WF-POLICY", "workflow file is missing from policy"))

    # Workflow-level permissions (optional if every job specifies its own).
    wf_perms: dict[str, str] | None = None
    wf_perms_invalid = False
    wf_perms_write_all = False
    if "permissions" in workflow:
        raw_wf_perms = workflow["permissions"]
        if raw_wf_perms == "write-all":
            wf_perms_write_all = True
        wf_perms, err = _validate_permissions_map(raw_wf_perms)
        if err is not None:
            wf_perms_invalid = True
            violations.append(Violation(filename, "workflow", "WF-PERMISSIONS", err))

    # Workflow-level secret leaks (outside jobs, e.g. workflow env).
    non_job_section = {k: v for k, v in workflow.items() if k != "jobs"}
    _check_env_contexts(workflow.get("env"), filename, "workflow", "workflow", violations)
    wf_declared_secrets, _ = _check_context_paths(non_job_section, filename, "workflow", violations)
    if wf_declared_secrets:
        violations.append(
            Violation(
                filename,
                "workflow",
                "WF-SECRETS",
                f"declared secret(s) {sorted(wf_declared_secrets)} must not be referenced at workflow scope",
            )
        )

    jobs = workflow.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        violations.append(Violation(filename, "workflow", "WF-POLICY", "workflow must define a non-empty 'jobs' map"))
        return violations

    policy_jobs: dict[str, Any] = wf_policy["jobs"] if wf_policy is not None else {}
    if wf_policy is not None:
        for p_job_id in sorted(policy_jobs):
            if p_job_id not in jobs:
                violations.append(
                    Violation(filename, p_job_id, "WF-POLICY", "policy entry exists for missing job")
                )

    privileged_jobs: list[str] = []

    for job_id, job in jobs.items():
        if not isinstance(job_id, str):
            violations.append(Violation(filename, str(job_id), "WF-POLICY", "job ID must be a string"))
            continue
        if not isinstance(job, dict):
            violations.append(Violation(filename, job_id, "WF-POLICY", "job definition must be a mapping"))
            continue

        job_policy = policy_jobs.get(job_id)
        if wf_policy is not None and job_policy is None:
            violations.append(Violation(filename, job_id, "WF-POLICY", "job is missing from policy"))

        # Rule 2: effective permissions
        effective_perms: dict[str, str] | None = None
        job_write_all = False
        if "permissions" in job:
            raw_job_perms = job["permissions"]
            if raw_job_perms == "write-all":
                job_write_all = True
            effective_perms, err = _validate_permissions_map(raw_job_perms)
            if err is not None:
                violations.append(Violation(filename, job_id, "WF-PERMISSIONS", err))
        elif "permissions" in workflow:
            if not wf_perms_invalid:
                effective_perms = wf_perms
            elif wf_perms_write_all:
                job_write_all = True
        else:
            violations.append(
                Violation(filename, job_id, "WF-PERMISSIONS", "missing explicit permissions map on job or workflow")
            )

        if effective_perms is not None and job_policy is not None:
            if effective_perms != job_policy["permissions"]:
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-PERMISSIONS",
                        f"effective permissions {effective_perms} do not match policy {job_policy['permissions']}",
                    )
                )

        # Rule 3: secrets & secrets: inherit
        secrets_inherit = False
        if "secrets" in job:
            if job["secrets"] == "inherit":
                secrets_inherit = True
                violations.append(
                    Violation(filename, job_id, "WF-SECRETS", "'secrets: inherit' is forbidden")
                )
        _check_env_contexts(job.get("env"), filename, job_id, "job", violations)
        declared_secrets, unresolved_secret = _check_context_paths(job, filename, job_id, violations, job_scope=True)
        if job_policy is not None:
            allowed_secrets = {name.upper() for name in job_policy["secrets"]}
            disallowed = sorted(declared_secrets - allowed_secrets)
            if disallowed:
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-SECRETS",
                        f"secret(s) {disallowed} are not listed in job policy",
                    )
                )

        # Determine privilege status
        write_scopes = (
            sorted(k for k, v in effective_perms.items() if v == "write")
            if effective_perms is not None
            else ([] if not job_write_all else ["write-all"])
        )
        has_write = bool(write_scopes)
        has_secrets = bool(declared_secrets) or secrets_inherit or unresolved_secret
        is_privileged = has_write or has_secrets
        if is_privileged:
            privileged_jobs.append(job_id)

        # Rule 4: no declared secret + any write permission
        if has_write and has_secrets:
            secret_desc = sorted(declared_secrets)
            if secrets_inherit:
                secret_desc.append("inherit")
            if unresolved_secret:
                secret_desc.append("unresolved secrets context")
            violations.append(
                Violation(
                    filename,
                    job_id,
                    "WF-SECRET-WRITE",
                    f"job combines declared secret(s) {secret_desc} with write permission(s) {write_scopes}",
                )
            )

        # Rule 7 (job-level reusable workflow call)
        if "uses" in job:
            violations.append(
                Violation(
                    filename,
                    job_id,
                    "WF-USES",
                    f"reusable workflow call 'jobs.{job_id}.uses' is forbidden: {job['uses']!r}",
                )
            )

        # Rule 6: external repository checks
        allowed_external_repo: str | None = job_policy["external_repo"] if job_policy is not None else None
        if allowed_external_repo is not None:
            if effective_perms is not None and effective_perms != {"contents": "read"}:
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-EXTERNAL-REPO",
                        f"job allowed to read external repo '{allowed_external_repo}' must have exact permissions {{'contents': 'read'}}",
                    )
                )
            if has_secrets or (job_policy is not None and job_policy["secrets"]):
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-EXTERNAL-REPO",
                        f"job allowed to read external repo '{allowed_external_repo}' must have no declared secrets",
                    )
                )

        # Steps checks (Rules 6, 7, 8, 10)
        steps = job.get("steps")
        if steps is not None and not isinstance(steps, list):
            violations.append(Violation(filename, job_id, "WF-USES", "job 'steps' must be a list"))
            steps = []
        steps = steps or []

        if is_privileged and _is_continue_on_error_enabled(job.get("continue-on-error")):
            violations.append(
                Violation(
                    filename,
                    job_id,
                    "WF-CONTINUE-ON-ERROR",
                    "privileged job must not set 'continue-on-error: true'",
                )
            )

        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                violations.append(Violation(filename, job_id, "WF-USES", f"step {idx} must be a mapping"))
                continue

            if "uses" in step:
                _check_uses_ref(step["uses"], filename, job_id, violations)
                uses_val = step["uses"]
                if isinstance(uses_val, str) and uses_val.split("@", 1)[0].strip().lower() == "actions/checkout":
                    with_map = step.get("with")
                    if isinstance(with_map, dict) and "repository" in with_map and with_map["repository"] is not None:
                        repo_val = str(with_map["repository"]).strip()
                        if not THIS_REPO_EXPR_RE.fullmatch(repo_val):
                            if allowed_external_repo is None:
                                violations.append(
                                    Violation(
                                        filename,
                                        job_id,
                                        "WF-EXTERNAL-REPO",
                                        f"actions/checkout references external repository '{repo_val}' without policy allowance",
                                    )
                                )
                            else:
                                if _normalize_repo_name(repo_val) != _normalize_repo_name(allowed_external_repo):
                                    violations.append(
                                        Violation(
                                            filename,
                                            job_id,
                                            "WF-EXTERNAL-REPO",
                                            f"actions/checkout repository '{repo_val}' does not match policy '{allowed_external_repo}'",
                                        )
                                    )
                                persist = with_map.get("persist-credentials")
                                if not (
                                    persist is False
                                    or (isinstance(persist, str) and persist.strip().lower() == "false")
                                ):
                                    violations.append(
                                        Violation(
                                            filename,
                                            job_id,
                                            "WF-EXTERNAL-REPO",
                                            f"actions/checkout of external repository '{repo_val}' must set 'persist-credentials: false'",
                                        )
                                    )

            if "run" in step:
                run_val = step["run"]
                if isinstance(run_val, str):
                    _check_untrusted_run_exprs(run_val, filename, job_id, violations)
                    _check_run_external_repo(run_val, allowed_external_repo, filename, job_id, violations)

            if is_privileged and _is_continue_on_error_enabled(step.get("continue-on-error")):
                step_label = step.get("name") or f"index {idx}"
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-CONTINUE-ON-ERROR",
                        f"step '{step_label}' in privileged job must not set 'continue-on-error: true'",
                    )
                )

    is_privileged_workflow = bool(privileged_jobs) or bool(wf_declared_secrets)
    is_scheduled = "schedule" in triggers

    # Rule 5 (and Rule 10 pull_request + write): privileged workflow triggers
    if is_privileged_workflow and triggers:
        disallowed_triggers = [t for t in triggers if t not in PRIVILEGED_ALLOWED_TRIGGERS]
        if disallowed_triggers:
            violations.append(
                Violation(
                    filename,
                    "workflow",
                    "WF-PRIV-TRIGGER",
                    f"privileged workflow may only be triggered by schedule or workflow_dispatch, got {disallowed_triggers}",
                )
            )

    # Rule 9: schedule concurrency & timeout-minutes on privileged/scheduled workflows
    if is_scheduled:
        concurrency = workflow.get("concurrency")
        if not isinstance(concurrency, dict):
            violations.append(
                Violation(
                    filename,
                    "workflow",
                    "WF-CONCURRENCY",
                    "scheduled workflow must define workflow-level 'concurrency' mapping with 'cancel-in-progress: false'",
                )
            )
        else:
            group = concurrency.get("group")
            cancel = concurrency.get("cancel-in-progress")
            if not isinstance(group, str) or not group.strip():
                violations.append(
                    Violation(
                        filename,
                        "workflow",
                        "WF-CONCURRENCY",
                        "scheduled workflow 'concurrency' must define a non-empty 'group'",
                    )
                )
            if cancel is not False:
                violations.append(
                    Violation(
                        filename,
                        "workflow",
                        "WF-CONCURRENCY",
                        "scheduled workflow 'concurrency' must set 'cancel-in-progress: false'",
                    )
                )

    if is_privileged_workflow or is_scheduled:
        for job_id, job in jobs.items():
            if not isinstance(job_id, str) or not isinstance(job, dict):
                continue
            timeout = job.get("timeout-minutes")
            if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
                violations.append(
                    Violation(
                        filename,
                        job_id,
                        "WF-TIMEOUT",
                        "job in privileged or scheduled workflow must set positive 'timeout-minutes'",
                    )
                )

    return violations


def check_workflows(workflows_dir: Path = DEFAULT_WORKFLOWS_DIR, policy_file: Path = DEFAULT_POLICY_FILE) -> list[Violation]:
    """Validate all workflows in workflows_dir against policy_file and security rules."""
    if not workflows_dir.is_dir():
        raise PolicyError(f"workflows directory does not exist: {workflows_dir}")

    policy = load_policy(policy_file)
    policy_workflows: dict[str, Any] = policy["workflows"]

    workflow_files = sorted(
        p for p in workflows_dir.iterdir()
        if p.suffix in {".yml", ".yaml"} and (p.is_file() or p.is_symlink())
    )

    violations: list[Violation] = []
    seen_filenames: set[str] = set()
    for wf_path in workflow_files:
        if wf_path.is_symlink():
            raise PolicyError(f"workflow file must not be a symlink: {wf_path}")
        seen_filenames.add(wf_path.name)
        workflow = load_workflow_yaml(wf_path)
        violations.extend(check_workflow(wf_path, workflow, policy_workflows, wf_path.name))

    for policy_wf_name in sorted(policy_workflows):
        if policy_wf_name not in seen_filenames:
            violations.append(
                Violation(policy_wf_name, "workflow", "WF-POLICY", "policy entry exists for missing workflow file")
            )

    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workflows",
        type=Path,
        default=DEFAULT_WORKFLOWS_DIR,
        help="Directory containing GitHub Actions workflow YAML files (default: .github/workflows)",
    )
    parser.add_argument(
        "--policy",
        type=Path,
        default=DEFAULT_POLICY_FILE,
        help="Path to workflow least-privilege policy JSON (default: .github/workflow-policy.json)",
    )
    args = parser.parse_args(argv)

    try:
        violations = check_workflows(args.workflows, args.policy)
    except PolicyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if violations:
        for violation in violations:
            print(violation.format())
        return 1

    print(f"Workflow least-privilege checks passed ({args.workflows}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
