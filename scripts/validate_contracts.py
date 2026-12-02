#!/usr/bin/env python3
"""Validate documentation contracts and evidence against committed snapshots."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "apps/agent/contracts"
FIXTURES = ROOT / "tests/fixtures/contracts"
SNAPSHOTS = ROOT / "tests/fixtures/snapshots/analytics-platform"
SCHEMA_NAMES = {
    "bundle": "source_bundle",
    "proposal": "doc_proposal",
    "verdict": "review_verdict",
    "catalog": "trace_catalog",
    "journal": "usage_journal",
    "credit_audit": "credit_audit_manifest",
    "credit_audit_record": "credit_audit_record",
}
SNAPSHOT_TYPES = {
    "git": ("git-tree.json", "git_tree", "entries", ("path",), ("path",)),
    "storybook": ("storybook-index.json", "storybook_index", "entries", ("id",), ("story_id",)),
    "endpoint": ("endpoints.json", "endpoint_catalog", "endpoints", ("id",), ("endpoint_id",)),
    "db_table": ("db-tables.json", "db_schema", "tables", ("schema", "table"), ("schema", "table")),
    "db_view": ("db-views.json", "db_views", "views", ("schema", "view"), ("schema", "view")),
    "route": ("routes.json", "api_routes", "routes", ("method", "path"), ("method", "path")),
    "component_prop": ("component-props.json", "component_props", "props", ("component", "prop"), ("component", "prop")),
}
REPO_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*$")
FEATURE_SLUG = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")

FORMATS = FormatChecker()
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt](?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]"
    r"(?:\.[0-9]+)?(?:[Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


@FORMATS.checks("date-time", raises=ValueError)
def valid_timestamp(value: object) -> bool:
    if not isinstance(value, str):
        return True  # JSON Schema checks the type separately.
    return bool(TIMESTAMP.fullmatch(value) and datetime.fromisoformat(value.upper()))


@FORMATS.checks("uri", raises=ValueError)
def valid_document_uri(value: object) -> bool:
    if not isinstance(value, str):
        return True
    if re.search(r"[\s\x00-\x1f\x7f\\]", value):
        return False
    url = urlsplit(value)
    return url.scheme in {"http", "https"} and bool(url.hostname) and url.port != 0


@dataclass
class ValidationResult:
    issues: list[str] = field(default_factory=list)
    unchecked: list[str] = field(default_factory=list)
    verdict_status: str | None = None


@dataclass
class Snapshot:
    repository: str
    revision: str
    locator: str
    entries: dict[tuple[str, ...], dict]
    unresolved_view_changes: tuple[dict, ...] = ()
    observed_revision: str | None = None


def may_send_to_external_provider(bundle: dict) -> bool:
    """Check source classifications on a bundle, denying absent and unknown values."""
    sources = bundle.get("sources")
    return isinstance(sources, list) and bool(sources) and all(
        isinstance(source, dict) and source.get("classification") in ("public", "externally_approved")
        for source in sources
    )


def reject_constant(_value: str) -> None:
    raise ValueError("non-JSON numeric constant")


def finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        reject_constant(value)
    return number


def unique_keys(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON property")
    return result


def parse_json(text: str):
    return json.loads(
        text, parse_constant=reject_constant, parse_float=finite_float, object_pairs_hook=unique_keys
    )


def read_json(path: Path):
    return parse_json(path.read_text(encoding="utf-8"))


def canonical_json_hash(value: dict) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def proposal_hash(proposal: dict) -> str:
    return canonical_json_hash(proposal)


def repository_key(repository: str) -> str:
    return repository.lower()


def read_validators(result: ValidationResult) -> dict[str, Draft202012Validator]:
    schemas = {}
    for path in sorted(SCHEMAS.glob("*.json")):
        try:
            schema = read_json(path)
            Draft202012Validator.check_schema(schema)
            schemas[path.name.removesuffix(".schema.json")] = schema
        except (OSError, ValueError, SchemaError):
            result.issues.append(f"{path.name}: invalid schema")
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values() if "$id" in schema
    )
    validators = {
        name: Draft202012Validator(schema, format_checker=FORMATS, registry=registry)
        for name, schema in schemas.items()
    }
    for name in SCHEMA_NAMES.values():
        if name not in validators:
            result.issues.append(f"{name}.schema.json: no usable schema")
    return validators


def schema_issues(value, label: str, validator: Draft202012Validator) -> list[str]:
    issues = []
    for error in validator.iter_errors(value):
        # Instance paths can include submitted keys. Only echo names from schema properties.
        schema_path = list(error.absolute_schema_path)
        properties = iter(
            name for keyword, name in zip(schema_path, schema_path[1:])
            if keyword == "properties"
        )
        expected = next(properties, None)
        parts = []
        for part in error.absolute_path:
            if isinstance(part, int):
                parts.append(str(part))
            elif part == expected:
                parts.append(expected)
                expected = next(properties, None)
            else:
                parts.append("<property>")
        if error.validator == "additionalProperties":
            parts.append("<property>")
        location = ".".join(parts) or "<root>"
        issues.append(f"{label} {location}: schema violation ({error.validator})")
    return issues


def validate_journal(path: Path, validator: Draft202012Validator, result: ValidationResult) -> None:
    try:
        with path.open(encoding="utf-8") as entries:
            for number, line in enumerate(entries, 1):
                label = f"journal:{number}"
                try:
                    entry = parse_json(line)
                except ValueError:
                    result.issues.append(f"{label}: invalid JSON entry")
                    continue
                result.issues.extend(schema_issues(entry, label, validator))
    except (OSError, UnicodeError):
        result.issues.append("journal: could not read JSON Lines file")


def _validate_unresolved_view_changes(entries: object) -> None:
    if not isinstance(entries, list):
        raise ValueError("invalid unresolved view changes")
    for change in entries:
        if (
            not isinstance(change, dict)
            or not isinstance(change.get("file"), str)
            or not change["file"]
            or type(change.get("line")) is not int
            or change["line"] < 1
            or change.get("kind") not in ("rename", "set_schema", "dynamic_alter")
        ):
            raise ValueError("invalid unresolved view change")
        if "content_hash" in change and (
            not isinstance(change["content_hash"], str)
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", change["content_hash"])
        ):
            raise ValueError("invalid unresolved view content hash")
        for field in ("source", "target"):
            if field not in change:
                continue
            name = change[field]
            if (
                not isinstance(name, dict)
                or not name
                or any(key not in ("schema", "view") or not isinstance(value, str) or not value
                       for key, value in name.items())
            ):
                raise ValueError("invalid unresolved view name")


def read_snapshot(directory: Path, kind: str) -> Snapshot:
    filename, expected_kind, entries_key, keys, _ = SNAPSHOT_TYPES[kind]
    data = read_json(directory / filename)
    header = data["snapshot"]
    entries = data[entries_key]
    if (
        header["kind"] != expected_kind
        or not isinstance(entries, list)
        or not isinstance(header["repository"], str)
        or not re.fullmatch(r"[a-fA-F0-9]{40}", header["revision"])
        or not isinstance(header["locator"], str)
        or type(header["entry_count"]) is not int
        or header["entry_count"] != len(entries)
    ):
        raise ValueError("invalid snapshot header or entry count")
    if kind == "db_view" and "unresolved" in data:
        _validate_unresolved_view_changes(data["unresolved"])
    indexed: dict[tuple[str, ...], dict] = {}
    for entry in entries:
        identifier = tuple(entry[key] for key in keys)
        if not all(isinstance(value, str) and value for value in identifier):
            raise ValueError("invalid snapshot identifier")
        if identifier in indexed:
            raise ValueError("duplicate snapshot identifiers")
        if kind not in ("git", "storybook", "endpoint") and not isinstance(entry.get("locator"), str):
            raise ValueError("invalid snapshot entry locator")
        indexed[identifier] = entry
    unresolved = tuple(data.get("unresolved", ())) if kind == "db_view" else ()
    observed = None
    if kind == "storybook":
        observed = header.get("observed_revision", header["revision"])
        if not isinstance(observed, str) or not re.fullmatch(r"[a-fA-F0-9]{40}", observed):
            raise ValueError("invalid Storybook observed revision")
        if header.get("story_ids_reverified") is True and observed.lower() != header["revision"].lower():
            raise ValueError("Storybook re-verification disagrees with observed revision")
    return Snapshot(header["repository"], header["revision"], header["locator"], indexed, unresolved, observed)


def snapshot_evidence(kind: str, snapshot: Snapshot, entry: dict) -> tuple[str, str]:
    """Return the display locator and canonical hash of a non-Git snapshot entry."""
    locator = snapshot.locator if kind in ("storybook", "endpoint") else entry["locator"]
    return locator, canonical_json_hash(entry)


def git_display_locator(source: dict) -> str:
    locator = source["path"]
    if "start_line" in source:
        locator += f"#L{int(source['start_line'])}"
    if "end_line" in source:
        locator += f"-L{int(source['end_line'])}"
    return locator


def _validate_git_source(
    source: dict, label: str, filename: str, entry: dict,
    result: ValidationResult,
) -> bool:
    if entry.get("is_symlink"):
        result.issues.append(f"{label}: git path is a symlink, not a regular file blob")
        return False
    if "start_line" in source:
        if entry.get("is_binary") or type(entry.get("line_count")) is not int:
            result.issues.append(f"{label}: line range not valid for binary git file")
            return False
        if "end_line" in source and source["end_line"] < source["start_line"]:
            result.issues.append(f"{label}: end_line precedes start_line")
            return False
        line_count = entry["line_count"]
        if source["start_line"] > line_count or ("end_line" in source and source["end_line"] > line_count):
            result.issues.append(f"{label}: line range exceeds file line count")
            return False
    else:
        sha = entry.get("sha256")
        if not isinstance(sha, str) or source["content_hash"].lower() != sha.lower():
            result.issues.append(f"{label}: content_hash does not match {filename}")
            return False
    if source["locator"] != git_display_locator(source):
        result.issues.append(f"{label}: locator drift from structured git path and lines")
        return False
    return True


def _validate_typed_source(
    source: dict, label: str, filename: str, snapshot: Snapshot, entry: dict,
    result: ValidationResult,
) -> bool:
    try:
        locator, content_hash = snapshot_evidence(source["kind"], snapshot, entry)
    except ValueError:
        result.issues.append(f"{label}: could not hash entry from {filename}")
        return False
    locator_matches = source["locator"] == locator
    hash_matches = source["content_hash"].lower() == content_hash
    if not locator_matches:
        result.issues.append(f"{label}: locator drift from {filename}")
    if not hash_matches:
        result.issues.append(f"{label}: content_hash does not match {filename}")
    observed_matches = source.get("observed_revision", source["revision"]) == (
        snapshot.observed_revision or snapshot.revision
    )
    if not observed_matches:
        result.issues.append(f"{label}: observed revision does not match {filename}")
    return locator_matches and hash_matches and observed_matches


def validate_sources(bundle: dict, directory: Path, result: ValidationResult) -> tuple[set[str], dict[str, tuple[str, str]]]:
    refs: set[str] = set()
    checked: dict[str, tuple[str, str]] = {}
    bundle_repository = repository_key(bundle["repository"])
    snapshots: dict[str, Snapshot | None] = {}
    for source in bundle["sources"]:
        ref, kind = source["ref"], source["kind"]
        label = f"bundle source {ref}"
        if ref in refs:
            result.issues.append(f"{label}: duplicate source ref")
            checked.pop(ref, None)
            continue
        refs.add(ref)
        source_repository = repository_key(source["repository"])
        revision_matches = source_repository != bundle_repository or source["revision"] == bundle["revision"]
        if not revision_matches:
            result.issues.append(f"{label}: source revision does not match bundle revision")
        if kind not in SNAPSHOT_TYPES:
            result.unchecked.append(f"{label} ({kind}): locator not checked offline")
            continue
        filename, _, _, _, fields = SNAPSHOT_TYPES[kind]
        if kind not in snapshots:
            try:
                snapshots[kind] = read_snapshot(directory, kind)
            except (OSError, ValueError, KeyError, TypeError):
                result.issues.append(f"snapshot {filename}: could not load snapshot")
                snapshots[kind] = None
        snapshot = snapshots[kind]
        if snapshot is None:
            continue
        if repository_key(snapshot.repository) != source_repository:
            result.issues.append(f"{label}: snapshot repository does not match source repository")
        elif snapshot.revision != source["revision"]:
            result.issues.append(f"{label}: snapshot revision does not match source revision")
        else:
            identifier = tuple(source[field] for field in fields)
            entry = snapshot.entries.get(identifier)
            if entry is None:
                result.issues.append(f"{label}: {kind} ID absent from {filename}")
                continue
            if kind == "git":
                valid = _validate_git_source(source, label, filename, entry, result)
            else:
                valid = _validate_typed_source(source, label, filename, snapshot, entry, result)
            if valid and revision_matches:
                checked[ref] = (source_repository, snapshot.observed_revision or source["revision"])
    return refs, checked


def validate_refs(label: str, refs: list[str], known: set[str], result: ValidationResult) -> None:
    for index, ref in enumerate(refs):
        if ref not in known:
            result.issues.append(f"{label}.{index}: unresolved source ref")


def validate_catalog(
    catalog: dict, known: set[str], checked: dict[str, tuple[str, str]], result: ValidationResult,
) -> None:
    nodes = {node["id"]: node for node in catalog["nodes"]}
    ids: set[str] = set()
    for group in ("nodes", "edges"):
        for item in catalog[group]:
            label = f"catalog item {item['id']}"
            if item["id"] in ids:
                result.issues.append(f"{label}: duplicate catalog ID")
            ids.add(item["id"])
            evidence = item["evidence_refs"]
            validate_refs(f"{label} evidence_refs", evidence, known, result)
            if item["status"] == "verified":
                repository = item["owner"]["repository"] if group == "nodes" else catalog["repository"]
                item_revision = (repository_key(repository), item["revision"])
                if not any(checked.get(ref) == item_revision for ref in evidence):
                    result.issues.append(
                        f"{label}: verified status requires evidence resolved offline at the item's repository and revision"
                    )
            if group == "nodes":
                continue
            for field in ("from", "to"):
                node = nodes.get(item[field])
                if node is None:
                    result.issues.append(f"{label}: missing {field} node {item[field]}")
                elif item["status"] == "verified" and node["status"] == "blocked":
                    result.issues.append(f"{label}: verified edge has blocked {field} node {item[field]}")


def validate_relationships(documents: dict, snapshots: Path, result: ValidationResult) -> None:
    bundle = documents["bundle"]
    known, checked = validate_sources(bundle, snapshots, result)
    for kind, revision_key in (("proposal", "source_revision"), ("verdict", "source_revision"), ("catalog", "revision")):
        document = documents.get(kind)
        if document is None:
            continue
        if document["bundle_id"] != bundle["bundle_id"]:
            result.issues.append(f"{kind}: bundle_id does not match bundle")
        if document[revision_key] != bundle["revision"]:
            result.issues.append(f"{kind}: {revision_key} does not match bundle revision")
        if kind != "catalog" and document["doc_id"] != bundle["target_doc_id"]:
            result.issues.append(f"{kind}: doc_id does not match bundle target_doc_id")
        if kind == "catalog" and repository_key(document["repository"]) != repository_key(bundle["repository"]):
            result.issues.append("catalog: repository does not match bundle")

    proposal = documents.get("proposal")
    if proposal is not None:
        for section_index, section in enumerate(proposal["sections"]):
            for claim_index, claim in enumerate(section["claims"]):
                validate_refs(
                    f"proposal sections.{section_index}.claims.{claim_index}.source_refs",
                    claim["source_refs"], known, result,
                )

    verdict = documents.get("verdict")
    if verdict is not None:
        validate_refs("verdict source_refs", verdict["source_refs"], known, result)

    if "catalog" in documents:
        validate_catalog(documents["catalog"], known, checked, result)


def validate_verdict(verdict: dict, proposal: dict | None, result: ValidationResult) -> None:
    if proposal is None:
        result.unchecked.append("verdict: claim indices and proposal_hash not checked without a valid proposal")
        if "approval" in verdict:
            result.issues.append("verdict: approval requires a valid proposal")
        return

    try:
        expected_hash = proposal_hash(proposal)
    except UnicodeError:
        result.issues.append("proposal: could not encode canonical JSON as UTF-8")
    else:
        if verdict["proposal_hash"].lower() != expected_hash:
            result.issues.append("verdict: proposal_hash does not match proposal")

    section_index = int(verdict["section_index"])
    claim_index = int(verdict["claim_index"])
    sections = proposal["sections"]
    if section_index >= len(sections) or claim_index >= len(sections[section_index]["claims"]):
        result.issues.append("verdict: section_index and claim_index do not address a proposal claim")


def validate_contracts(
    bundle: Path, *, snapshots: Path = SNAPSHOTS, proposal: Path | None = None,
    verdict: Path | None = None, catalog: Path | None = None, journal: Path | None = None,
    credit_audit: Path | None = None,
) -> ValidationResult:
    result = ValidationResult()
    validators = read_validators(result)
    documents = {}
    for kind, path in (("bundle", bundle), ("proposal", proposal), ("verdict", verdict), ("catalog", catalog),
                       ("credit_audit", credit_audit)):
        validator = validators.get(SCHEMA_NAMES[kind])
        if path is None or validator is None:
            continue
        try:
            value = read_json(path)
        except (OSError, ValueError):
            result.issues.append(f"{kind}: could not read JSON")
            continue
        issues = schema_issues(value, kind, validator)
        if issues:
            result.issues.extend(issues)
        else:
            documents[kind] = value
    if journal is not None and "usage_journal" in validators:
        validate_journal(journal, validators["usage_journal"], result)
    if audit := documents.get("credit_audit"):
        # The shared impact module uses this validator for its schema helpers.
        from automation.sync.artifacts import validate_impact_semantics

        try:
            validate_impact_semantics(audit)
        except ValueError as exc:
            result.issues.append(f"credit_audit: {exc}")
        if audit["head"] != audit["base"] or any(
            source["old"] != source["new"] or source["old"]["revision"] != audit["base"]
            for doc in audit["documents"] for source in doc["sources"]
        ):
            result.issues.append("credit_audit: source coordinates must match the published pin on both sides")
    if "bundle" in documents:
        validate_relationships(documents, snapshots, result)
    if "verdict" in documents:
        validate_verdict(documents["verdict"], documents.get("proposal"), result)
        if not result.issues:
            result.verdict_status = "structurally_valid_only"
    return result


def _resolve_atlas_repo_name(catalog_path: Path, bundle_path: Path) -> str | None:
    for path in (catalog_path, bundle_path):
        if not path.is_file():
            continue
        try:
            doc = read_json(path)
        except (OSError, ValueError):
            continue
        repo = doc.get("repository") if isinstance(doc, dict) else None
        if isinstance(repo, str) and REPO_NAME_PATTERN.fullmatch(repo):
            _, repo_name = repo.split("/", 1)
            if repo_name not in (".", ".."):
                return repo_name
    return None


def validate_atlas_sets(atlas_dir: Path = ROOT / "atlas") -> tuple[int, list[tuple[str, ValidationResult]]]:
    """Validate `atlas/catalog/<name>.json` + `atlas/bundles/<name>.json` and standalone `atlas/bundles/<name>.json` against `atlas/snapshots/<repo name>/`."""
    catalog_dir = atlas_dir / "catalog"
    bundles_dir = atlas_dir / "bundles"
    catalog_paths = {p.stem: p for p in sorted(catalog_dir.glob("*.json"))} if catalog_dir.is_dir() else {}
    bundle_paths = {p.stem: p for p in sorted(bundles_dir.glob("*.json"))} if bundles_dir.is_dir() else {}
    names = sorted(set(catalog_paths) | set(bundle_paths))
    if not names:
        return 0, []
    snapshots_root = atlas_dir / "snapshots"
    results: list[tuple[str, ValidationResult]] = []
    for name in names:
        catalog_path = catalog_paths.get(name)
        bundle_path = bundle_paths.get(name)
        if bundle_path is None:
            res = ValidationResult(issues=[f"atlas {name}: missing bundle"])
            results.append((name, res))
            continue
        repo_name = _resolve_atlas_repo_name(catalog_path or bundle_path, bundle_path)
        if repo_name is None:
            res = ValidationResult(issues=[f"atlas {name}: could not determine snapshot repository"])
            results.append((name, res))
            continue
        snapshots_dir = snapshots_root / repo_name
        if not snapshots_dir.is_dir():
            res = ValidationResult(issues=[f"atlas {name}: missing snapshot directory"])
            results.append((name, res))
            continue
        res = validate_contracts(bundle_path, snapshots=snapshots_dir, catalog=catalog_path)
        results.append((name, res))
    return len(names), results


def validate_audit_records(atlas_dir: Path = ROOT / "atlas") -> ValidationResult:
    from automation.sync.pages import document_slug

    result = ValidationResult()
    validator = read_validators(result).get(SCHEMA_NAMES["credit_audit_record"])
    if validator is None:
        return result
    for path in sorted((atlas_dir / "audits").glob("*.json")):
        label = f"atlas/audits/{path.name}"
        try:
            record = read_json(path)
        except (OSError, ValueError):
            result.issues.append(f"{label}: could not read JSON")
            continue
        issues = schema_issues(record, label, validator)
        result.issues.extend(issues)
        if not issues and path.stem != document_slug(record["doc_id"]):
            result.issues.append(f"{label}: filename does not match doc_id")
    return result


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print-proposal-hash", type=Path, metavar="FILE")
    for name in ("bundle", "snapshots", "proposal", "verdict", "catalog", "journal"):
        parser.add_argument(f"--{name}", type=Path)
    args = parser.parse_args(argv)
    hash_file = args.print_proposal_hash
    del args.print_proposal_hash
    if hash_file is not None:
        if any(vars(args).values()):
            parser.error("--print-proposal-hash accepts only a proposal file")
        try:
            print(proposal_hash(read_json(hash_file)))
        except (OSError, ValueError):
            print("proposal: could not hash JSON", file=sys.stderr)
            return 1
        return 0
    atlas_count = 0
    atlas_results: list[tuple[str, ValidationResult]] = []
    if argv:
        if args.bundle is None or args.snapshots is None:
            parser.error("--bundle and --snapshots are required for custom inputs")
        result = validate_contracts(**vars(args))
    else:
        result = validate_contracts(
            FIXTURES / "bundle.json", proposal=FIXTURES / "proposal.json",
            verdict=FIXTURES / "verdict.json", catalog=FIXTURES / "catalog.json",
            journal=FIXTURES / "journal.jsonl", credit_audit=FIXTURES / "credit-audit-manifest.json",
        )
        atlas_count, atlas_results = validate_atlas_sets()
        result.issues.extend(validate_audit_records().issues)
    all_issues = list(result.issues)
    all_unchecked = list(result.unchecked)
    for name, atlas_res in atlas_results:
        all_issues.extend(f"[atlas/{name}] {issue}" for issue in atlas_res.issues)
        all_unchecked.extend(f"[atlas/{name}] {item}" for item in atlas_res.unchecked)
    for issue in all_issues:
        print(f"- {issue}", file=sys.stderr)
    if all_unchecked:
        print("Informational (not checked offline):")
        for item in all_unchecked:
            print(f"- {item}")
    if all_issues:
        return 1
    if result.verdict_status == "structurally_valid_only":
        print("Informational: verdict is structurally valid only. Reviewer kind and ID are self-declared.")
    if not argv:
        print(f"Checked {atlas_count} atlas set(s).")
    print("Contract checks passed (offline schemas and evidence snapshots).")
    return 0


if __name__ == "__main__":
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    sys.exit(main())
