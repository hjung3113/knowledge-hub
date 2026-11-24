"""Deterministic source-bundle exporter and drift checker."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from ._git import TreeBlob, read_tree_blobs, split_lines_keepends, verify_commit_exists
from .snapshot import dump_json

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POLICY = ROOT / "automation/policy/sources.json"
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate_contracts as vc  # noqa: E402


def canonical_entry_hash(entry: dict) -> str:
    """Hash a snapshot entry as canonical UTF-8 JSON (same canonicalization as proposal_hash)."""
    canonical = json.dumps(
        entry,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_policy(policy_path: Path = DEFAULT_POLICY) -> tuple[str, dict[str, str]]:
    data = vc.read_json(policy_path)
    default = data["default_classification"]
    repos = {vc.repository_key(repo): cls for repo, cls in data["repositories"].items()}
    return default, repos


def classify_repository(repository: str, default: str, repos: dict[str, str]) -> str:
    return repos.get(vc.repository_key(repository), default)


def _read_snapshot_with_header(directory: Path, kind: str) -> tuple[dict, vc.Snapshot]:
    filename = vc.SNAPSHOT_TYPES[kind][0]
    raw = vc.read_json(directory / filename)
    snap = vc.read_snapshot(directory, kind)
    return raw["snapshot"], snap


def _expected_source_fields(
    loc: dict,
    *,
    default_repository: str,
    default_revision: str,
    repo_dir: Path,
    snapshots_dir: Path,
    policy: tuple[str, dict[str, str]],
    blob_cache: dict[str, dict[str, TreeBlob]],
    snapshot_cache: dict[str, tuple[dict, vc.Snapshot]],
) -> dict:
    kind = loc["kind"]
    src_repo = loc.get("repository", default_repository)
    src_rev = loc.get("revision", default_revision)
    if vc.repository_key(src_repo) == vc.repository_key(default_repository) and src_rev != default_revision:
        raise ValueError(f"source {loc['ref']}: primary-repository revision differs from bundle revision")

    default_cls, repo_cls_map = policy
    classification = classify_repository(src_repo, default_cls, repo_cls_map)

    if kind not in vc.SNAPSHOT_TYPES:
        raise ValueError(f"source {loc['ref']}: kind {kind!r} cannot be resolved offline")

    if kind not in snapshot_cache:
        snapshot_cache[kind] = _read_snapshot_with_header(snapshots_dir, kind)
    snap_header, snap = snapshot_cache[kind]
    if vc.repository_key(snap.repository) != vc.repository_key(src_repo):
        raise ValueError(f"source {loc['ref']}: snapshot repository {snap.repository!r} != {src_repo!r}")
    if snap.revision.lower() != src_rev.lower():
        raise ValueError(f"source {loc['ref']}: snapshot revision {snap.revision} != {src_rev}")

    fields = vc.SNAPSHOT_TYPES[kind][4]
    identifier = tuple(loc[field] for field in fields)
    entry = snap.entries.get(identifier)
    if entry is None:
        raise ValueError(f"source {loc['ref']}: unresolved {kind} locator {identifier!r}")

    out: dict[str, object] = {
        "ref": loc["ref"],
        "kind": kind,
        "repository": src_repo,
        "revision": src_rev,
        "classification": classification,
    }

    if kind == "git":
        path = loc["path"]
        if entry.get("is_symlink"):
            raise ValueError(f"source {loc['ref']}: git path {path!r} is a symlink, not a regular file blob")
        rev_key = src_rev.lower()
        if rev_key not in blob_cache:
            verify_commit_exists(repo_dir, rev_key)
            blob_cache[rev_key] = read_tree_blobs(repo_dir, rev_key)
        blobs = blob_cache[rev_key]
        blob = blobs.get(path)
        if blob is None or blob.is_symlink:
            raise ValueError(f"source {loc['ref']}: git path {path!r} missing from checkout at {rev_key}")
        if blob.sha256.lower() != str(entry.get("sha256", "")).lower():
            raise ValueError(f"source {loc['ref']}: checkout hash for {path!r} differs from git-tree.json")

        if "start_line" in loc:
            if blob.is_binary or blob.line_count is None or entry.get("is_binary"):
                raise ValueError(f"source {loc['ref']}: line range not valid for binary file {path!r}")
            start_line = int(loc["start_line"])
            end_line = int(loc["end_line"]) if "end_line" in loc else start_line
            if end_line < start_line:
                raise ValueError(f"source {loc['ref']}: end_line ({end_line}) < start_line ({start_line})")
            if end_line > blob.line_count:
                raise ValueError(f"source {loc['ref']}: line {end_line} exceeds file line count {blob.line_count}")
            lines = split_lines_keepends(blob.data)
            target_bytes = b"".join(lines[start_line - 1 : end_line])
            content_hash = "sha256:" + hashlib.sha256(target_bytes).hexdigest()
            derived_locator = f"{path}#L{start_line}-L{end_line}" if "end_line" in loc else f"{path}#L{start_line}"
        else:
            content_hash = blob.sha256
            derived_locator = path
    else:
        content_hash = canonical_entry_hash(entry)
        derived_locator = snap_header["locator"] if kind in ("storybook", "endpoint") else entry["locator"]

    if "locator" in loc and loc["locator"] != derived_locator:
        raise ValueError(f"source {loc['ref']}: locator drift ({loc['locator']!r} != {derived_locator!r})")

    out["locator"] = derived_locator
    out["content_hash"] = content_hash
    for extra in ("path", "start_line", "end_line", "story_id", "endpoint_id", "schema", "table", "view", "method", "component", "prop"):
        if extra in loc:
            out[extra] = loc[extra]
    return out


def _validate_spec(spec: dict) -> None:
    validator = vc.Draft202012Validator(
        vc.read_json(vc.SCHEMAS / "bundle_spec.schema.json"),
        format_checker=vc.FORMATS,
    )
    issues = vc.schema_issues(spec, "spec", validator)
    if issues:
        raise ValueError("; ".join(issues))
    seen_refs: set[str] = set()
    for loc in spec["locators"]:
        if loc["ref"] in seen_refs:
            raise ValueError(f"spec: duplicate locator ref {loc['ref']!r}")
        seen_refs.add(loc["ref"])


def export_bundle(
    spec_path: Path,
    repo_dir: Path,
    snapshots_dir: Path,
    out_path: Path,
    *,
    collected_at: str | None = None,
    policy_path: Path = DEFAULT_POLICY,
) -> dict:
    spec = vc.read_json(spec_path)
    _validate_spec(spec)

    if collected_at is None:
        stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    else:
        if not vc.valid_timestamp(collected_at):
            raise ValueError(f"invalid RFC 3339 date-time for --collected-at: {collected_at!r}")
        stamp = collected_at

    policy = load_policy(policy_path)
    blob_cache: dict[str, dict[str, TreeBlob]] = {}
    snapshot_cache: dict[str, tuple[dict, vc.Snapshot]] = {}

    sources = [
        _expected_source_fields(
            loc,
            default_repository=spec["repository"],
            default_revision=spec["revision"],
            repo_dir=repo_dir,
            snapshots_dir=snapshots_dir,
            policy=policy,
            blob_cache=blob_cache,
            snapshot_cache=snapshot_cache,
        )
        for loc in spec["locators"]
    ]

    bundle = {
        "bundle_id": spec["bundle_id"],
        "target_doc_id": spec["target_doc_id"],
        "repository": spec["repository"],
        "revision": spec["revision"],
        "collected_at": stamp,
        "sources": sources,
    }

    with tempfile.TemporaryDirectory() as tmp:
        tmp_bundle = Path(tmp) / "bundle.json"
        tmp_bundle.write_text(dump_json(bundle), encoding="utf-8")
        result = vc.validate_contracts(tmp_bundle, snapshots=snapshots_dir)
        if result.issues:
            raise ValueError("exported bundle failed validation: " + "; ".join(result.issues))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dump_json(bundle), encoding="utf-8")
    return bundle


def check_bundle(
    bundle_path: Path,
    repo_dir: Path,
    snapshots_dir: Path,
    *,
    spec_path: Path | None = None,
    policy_path: Path = DEFAULT_POLICY,
) -> list[str]:
    issues: list[str] = []
    validation = vc.validate_contracts(bundle_path, snapshots=snapshots_dir)
    issues.extend(validation.issues)
    if issues:
        return issues

    bundle = vc.read_json(bundle_path)
    policy = load_policy(policy_path)
    blob_cache: dict[str, dict[str, TreeBlob]] = {}
    snapshot_cache: dict[str, tuple[dict, vc.Snapshot]] = {}

    if spec_path is not None:
        spec = vc.read_json(spec_path)
        _validate_spec(spec)
        for key in ("bundle_id", "target_doc_id", "repository", "revision"):
            if bundle[key] != spec[key]:
                issues.append(f"bundle {key} ({bundle[key]!r}) does not match spec ({spec[key]!r})")
        spec_by_ref = {loc["ref"]: loc for loc in spec["locators"]}
        bundle_refs = [src["ref"] for src in bundle["sources"]]
        if bundle_refs != list(spec_by_ref):
            issues.append("bundle source refs do not match spec locators")
        else:
            for src in bundle["sources"]:
                loc = spec_by_ref[src["ref"]]
                for field in ("kind", "path", "start_line", "end_line", "story_id", "endpoint_id", "schema", "table", "view", "method", "component", "prop"):
                    if src.get(field) != loc.get(field):
                        issues.append(f"bundle source {src['ref']}: {field} differs from spec")

    for src in bundle["sources"]:
        loc_input = {k: v for k, v in src.items() if k not in ("classification", "content_hash", "locator")}
        try:
            expected = _expected_source_fields(
                loc_input,
                default_repository=bundle["repository"],
                default_revision=bundle["revision"],
                repo_dir=repo_dir,
                snapshots_dir=snapshots_dir,
                policy=policy,
                blob_cache=blob_cache,
                snapshot_cache=snapshot_cache,
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            issues.append(str(exc))
            continue
        if src["locator"] != expected["locator"]:
            issues.append(f"bundle source {src['ref']}: locator drift ({src['locator']!r} != {expected['locator']!r})")
        if src["content_hash"].lower() != str(expected["content_hash"]).lower():
            issues.append(
                f"bundle source {src['ref']}: content_hash drift ({src['content_hash']} != {expected['content_hash']})"
            )
        if src["classification"] != expected["classification"]:
            issues.append(
                f"bundle source {src['ref']}: classification drift ({src['classification']} != {expected['classification']})"
            )
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--repo-dir", type=Path, required=True)
    parser.add_argument("--snapshots", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--collected-at")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--check", nargs="?", const="__FLAG__", default=None)
    args = parser.parse_args(argv)

    if args.check is not None:
        target = args.bundle or args.out if args.check == "__FLAG__" else Path(args.check)
        if target is None:
            parser.error("--check requires a bundle path (--check <file>, --bundle <file>, or --out <file>)")
        try:
            issues = check_bundle(
                target,
                args.repo_dir,
                args.snapshots,
                spec_path=args.spec,
                policy_path=args.policy,
            )
        except (OSError, ValueError) as exc:
            print(f"bundle check failed: {exc}", file=sys.stderr)
            return 1
        if issues:
            for issue in issues:
                print(f"- {issue}", file=sys.stderr)
            return 1
        print(f"Bundle check passed: {target}")
        return 0

    if args.spec is None or args.out is None:
        parser.error("--spec and --out are required unless --check is used")
    try:
        bundle = export_bundle(
            args.spec,
            args.repo_dir,
            args.snapshots,
            args.out,
            collected_at=args.collected_at,
            policy_path=args.policy,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"bundle export failed: {exc}", file=sys.stderr)
        return 1
    print(f"Bundle written to {args.out}: {len(bundle['sources'])} source(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
