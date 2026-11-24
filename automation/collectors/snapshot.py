"""Deterministic snapshot collector reading a target repo via git plumbing."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from ._git import TreeBlob, read_tree_blobs, verify_commit_exists
from ._routes import extract_routes
from ._sql_views import extract_views

REPO_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*$")


def dump_json(data: object) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def _write_json(path: Path, data: object) -> None:
    path.write_text(dump_json(data), encoding="utf-8")


def build_git_tree_snapshot(blobs: dict[str, TreeBlob], repository: str, revision: str) -> dict:
    entries = []
    for path in sorted(blobs):
        blob = blobs[path]
        entry: dict[str, object] = {
            "path": blob.path,
            "blob_id": blob.blob_id,
            "size": blob.size,
            "sha256": blob.sha256,
            "is_symlink": blob.is_symlink,
            "is_binary": blob.is_binary,
        }
        if blob.line_count is not None:
            entry["line_count"] = blob.line_count
        entries.append(entry)
    return {
        "snapshot": {
            "kind": "git_tree",
            "repository": repository,
            "revision": revision,
            "locator": ".",
            "extraction": "git ls-tree -r -z -l <revision> and git cat-file --batch",
            "entry_count": len(entries),
        },
        "entries": entries,
    }


def build_endpoints_snapshot(blobs: dict[str, TreeBlob], repository: str, revision: str) -> dict:
    rel_path = "packages/sdk/contract-schemas/endpoints.json"
    if rel_path not in blobs:
        raise FileNotFoundError(f"missing {rel_path} at {revision}")
    blob = blobs[rel_path]
    raw_entries = json.loads(blob.data.decode("utf-8"))
    endpoints = sorted(
        (
            {
                "id": entry["id"],
                "menuId": entry["menuId"],
                "permission": entry["permission"],
            }
            for entry in raw_entries
        ),
        key=lambda item: item["id"],
    )
    return {
        "snapshot": {
            "kind": "endpoint_catalog",
            "repository": repository,
            "revision": revision,
            "locator": rel_path,
            "content_hash": blob.sha256,
            "entry_count": len(endpoints),
        },
        "endpoints": endpoints,
    }


def build_db_tables_snapshot(blobs: dict[str, TreeBlob], repository: str, revision: str) -> dict:
    prefix = "apps/platform-api/src/db/schema/"
    schema_files = sorted(
        p for p in blobs
        if p.startswith(prefix) and p.endswith(".ts") and not blobs[p].is_symlink
    )
    texts = {p: blobs[p].data.decode("utf-8", errors="replace") for p in schema_files}

    schema_vars_by_file: dict[str, dict[str, str]] = {}
    for p, txt in texts.items():
        vars_map: dict[str, str] = {}
        for m in re.finditer(
            r"\b(?:export\s+)?const\s+(\w+)\s*=\s*pgSchema\(\s*['\"]([^'\"]+)['\"]\s*\)",
            txt,
        ):
            vars_map[m.group(1)] = m.group(2)
        schema_vars_by_file[p] = vars_map

    for p, txt in texts.items():
        for m in re.finditer(r"import\s*\{([^}]+)\}\s*from\s*['\"](\.[^'\"]+)['\"]", txt):
            names = [n.strip().split(" as ")[-1].strip() for n in m.group(1).split(",")]
            rel = m.group(2).removesuffix(".js") + ".ts"
            target = prefix + rel.lstrip("./")
            for name in names:
                if target in schema_vars_by_file and name in schema_vars_by_file[target]:
                    schema_vars_by_file[p][name] = schema_vars_by_file[target][name]

    tables: list[dict[str, str]] = []
    for p, txt in texts.items():
        vars_map = schema_vars_by_file[p]
        if not vars_map:
            continue
        pattern = re.compile(
            r"\b(" + "|".join(re.escape(k) for k in vars_map) + r")\.table\(\s*['\"]([^'\"]+)['\"]"
        )
        for m in pattern.finditer(txt):
            line = txt[: m.start()].count("\n") + 1
            tables.append({
                "schema": vars_map[m.group(1)],
                "table": m.group(2),
                "locator": f"{p}#L{line}",
            })
    tables.sort(key=lambda item: (item["schema"], item["table"]))
    return {
        "snapshot": {
            "kind": "db_schema",
            "repository": repository,
            "revision": revision,
            "locator": "apps/platform-api/src/db/schema",
            "extraction": "regex over drizzle pgSchema(...).table('name', ...) declarations; views, enums and migration-only objects are not included",
            "entry_count": len(tables),
        },
        "tables": tables,
    }


def build_db_views_snapshot(blobs: dict[str, TreeBlob], repository: str, revision: str) -> dict:
    prefix = "apps/platform-api/migrations/"
    sql_files = sorted(
        p for p in blobs
        if p.startswith(prefix)
        and "/" not in p[len(prefix):]
        and p.endswith(".sql")
        and not blobs[p].is_symlink
    )
    migration_pairs = [(p, blobs[p].data.decode("utf-8", errors="replace")) for p in sql_files]
    views, unresolved = extract_views(migration_pairs)
    return {
        "snapshot": {
            "kind": "db_views",
            "repository": repository,
            "revision": revision,
            "locator": "apps/platform-api/migrations",
            "extraction": "CREATE [OR REPLACE] [MATERIALIZED] VIEW and DROP [MATERIALIZED] VIEW across apps/platform-api/migrations/*.sql",
            "entry_count": len(views),
        },
        "views": views,
        **({"unresolved": unresolved} if unresolved else {}),
    }


def build_routes_snapshot(blobs: dict[str, TreeBlob], repository: str, revision: str) -> dict:
    routes, unparsed, parsed_calls = extract_routes(blobs)
    return {
        "snapshot": {
            "kind": "api_routes",
            "repository": repository,
            "revision": revision,
            "locator": "apps/platform-api/src/modules",
            "extraction": "Fastify route registrations (app.route and method shorthand) across apps/platform-api/src/modules/**",
            "entry_count": len(routes),
            "parsed_registrations": parsed_calls,
            "unparsed_registrations": len(unparsed),
        },
        "routes": routes,
        "unparsed": unparsed,
    }


def build_storybook_snapshot(
    raw_bytes: bytes,
    repository: str,
    revision: str,
    *,
    fetched_at: str,
    deployment_id: str | int,
    locator: str,
    raw_locator: str = "storybook-index.raw.json",
) -> dict:
    parsed = json.loads(raw_bytes.decode("utf-8"))
    raw_entries = parsed.get("entries", {})
    entries = sorted(
        (
            {
                "id": entry["id"],
                "type": entry["type"],
                "title": entry["title"],
            }
            for entry in raw_entries.values()
        ),
        key=lambda item: item["id"],
    )
    dep_val: str | int = int(deployment_id) if isinstance(deployment_id, str) and deployment_id.isdigit() else deployment_id
    return {
        "snapshot": {
            "kind": "storybook_index",
            "repository": repository,
            "revision": revision,
            "locator": locator,
            "revision_basis": "latest github-pages deployment SHA reported by the GitHub deployments API at fetch time; index.json itself carries no revision",
            "fetched_at": fetched_at,
            "deployment_id": dep_val,
            "raw_locator": raw_locator,
            "index_version": parsed.get("v", 5),
            "content_hash": "sha256:" + hashlib.sha256(raw_bytes).hexdigest(),
            "entry_count": len(entries),
        },
        "entries": entries,
    }


def collect_snapshots(
    repo_dir: Path,
    repository: str,
    revision: str,
    out_dir: Path,
    *,
    storybook_index: Path | None = None,
    storybook_fetched_at: str | None = None,
    storybook_deployment: str | None = None,
    storybook_locator: str | None = None,
) -> dict[str, int]:
    if not REPO_RE.fullmatch(repository):
        raise ValueError(f"invalid repository name: {repository!r}")
    rev = verify_commit_exists(repo_dir, revision)
    blobs = read_tree_blobs(repo_dir, rev)

    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    git_tree = build_git_tree_snapshot(blobs, repository, rev)
    _write_json(out_dir / "git-tree.json", git_tree)
    counts["git_tree"] = git_tree["snapshot"]["entry_count"]

    routes = build_routes_snapshot(blobs, repository, rev)
    _write_json(out_dir / "routes.json", routes)
    counts["routes"] = routes["snapshot"]["entry_count"]
    counts["routes_parsed"] = routes["snapshot"]["parsed_registrations"]
    counts["routes_unparsed"] = routes["snapshot"]["unparsed_registrations"]

    db_views = build_db_views_snapshot(blobs, repository, rev)
    _write_json(out_dir / "db-views.json", db_views)
    counts["db_views"] = db_views["snapshot"]["entry_count"]

    if "packages/sdk/contract-schemas/endpoints.json" in blobs:
        endpoints = build_endpoints_snapshot(blobs, repository, rev)
        _write_json(out_dir / "endpoints.json", endpoints)
        counts["endpoints"] = endpoints["snapshot"]["entry_count"]

    db_tables = build_db_tables_snapshot(blobs, repository, rev)
    _write_json(out_dir / "db-tables.json", db_tables)
    counts["db_tables"] = db_tables["snapshot"]["entry_count"]

    if storybook_index is not None:
        if not storybook_fetched_at or not storybook_deployment:
            raise ValueError("--storybook-fetched-at and --storybook-deployment are required with --storybook-index")
        raw_bytes = storybook_index.read_bytes()
        owner, name = repository.split("/", 1)
        locator = storybook_locator or f"https://{owner.lower()}.github.io/{name}/storybook/index.json"
        sb = build_storybook_snapshot(
            raw_bytes,
            repository,
            rev,
            fetched_at=storybook_fetched_at,
            deployment_id=storybook_deployment,
            locator=locator,
        )
        (out_dir / "storybook-index.raw.json").write_bytes(raw_bytes)
        _write_json(out_dir / "storybook-index.json", sb)
        counts["storybook"] = sb["snapshot"]["entry_count"]

    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--storybook-index", type=Path)
    parser.add_argument("--storybook-fetched-at")
    parser.add_argument("--storybook-deployment")
    parser.add_argument("--storybook-locator")
    args = parser.parse_args(argv)
    try:
        counts = collect_snapshots(
            args.repo_dir,
            args.repository,
            args.revision,
            args.out,
            storybook_index=args.storybook_index,
            storybook_fetched_at=args.storybook_fetched_at,
            storybook_deployment=args.storybook_deployment,
            storybook_locator=args.storybook_locator,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"snapshot collection failed: {exc}", file=sys.stderr)
        return 1
    summary = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
    print(f"Snapshots written to {args.out}: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
