"""Inspect a merged platform revision and prepare a deterministic docs artifact."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

import yaml

from automation.collectors._git import read_tree_blobs, verify_commit_exists
from automation.collectors.bundle import export_bundle, load_policy, vc
from automation.collectors.db_schema import regenerate as regenerate_database
from automation.collectors.db_schema_docs import DOC_DIR as DATABASE_DIR
from automation.collectors.glossary import (
    GLOSSARY_DIR, load_hub_pages, parse_glossary, read_glossary_from_git, render_glossary_files, write_or_check,
)
from automation.collectors.snapshot import collect_snapshots, dump_json
from automation.render import escape_text, one_line, validate_shape
from automation.sync.artifacts import (
    ATLAS, batch_decision, checked_relative, database_input_changes, input_hash, validate_impact, write_json,
)
from automation.sync.evidence import manifest_digest, snapshot_directory, write_excerpts
from automation.sync.inputs import analyze_source, changed_paths, git, range_commits, with_legacy_view_hashes
from automation.sync.likec4 import repin_platform_model
from automation.sync.pages import DOCS, LOG, change_summary, index_refs, repin_page, sync_log_navigation


def headers_in(directory):
    return {
        path.name: raw["snapshot"]
        for path in sorted(directory.glob("*.json"))
        if isinstance(raw := vc.read_json(path), dict) and "snapshot" in raw
    }


def snapshot_set(directory, headers):
    snapshots = {}
    for kind, (filename, *_fields) in vc.SNAPSHOT_TYPES.items():
        if filename in headers:
            snapshot = vc.read_snapshot(directory, kind)
            snapshots[kind] = dict(headers[filename], entries=snapshot.entries,
                                   unresolved_view_changes=snapshot.unresolved_view_changes,
                                   observed_revision=snapshot.observed_revision)
    return snapshots


def component_spec(root, base_headers, repository, base, head, head_blobs, renames):
    header = base_headers.get("component-props.json")
    if header is None:
        return None
    relative = checked_relative(header["locator"])
    if relative.parts[:2] != ("atlas", "specs"):
        raise ValueError("component snapshot locator must name an atlas spec")
    spec = vc.read_json(root / relative)
    if vc.repository_key(spec["repository"]) != repository.lower() or spec["revision"].lower() != base:
        raise ValueError("component extraction spec does not match the snapshot base")
    relocated = []
    for component in spec["components"]:
        old_path = component["source_path"]
        new_path = renames.get(old_path, old_path)
        blob = head_blobs.get(new_path)
        if not blob or blob.is_symlink or blob.is_binary:
            continue
        relocated.append(dict(component, source_path=new_path))
    return relative, dict(spec, revision=head, components=relocated)


def regenerate(repo, repository, head, base_dir, base_headers, target, components):
    options = {}
    if components:
        relative, spec = components
        updated = target.parent / "component-input" / relative.name
        write_json(updated, spec)
        options["components_spec"] = updated
    collect_snapshots(repo, repository, head, target, **options)
    if components:
        # The collector reads the temporary extraction spec. Publish its stable Hub path.
        path = target / "component-props.json"
        snapshot = vc.read_json(path)
        snapshot["snapshot"]["locator"] = relative.as_posix()
        write_json(path, snapshot)
    storybook = {"carried_forward": False, "observed_revision": None, "reverified": False}
    if header := base_headers.get("storybook-index.json"):
        index = vc.read_json(base_dir / "storybook-index.json")
        observed = header.get("observed_revision", header["revision"]).lower()
        index["snapshot"].update(
            revision=head, observed_revision=observed, story_ids_reverified=False,
            revision_basis="Carried forward from the observed deployment; revision is the batch coordinate.",
        )
        write_json(target / "storybook-index.json", index)
        shutil.copyfile(base_dir / "storybook-index.raw.json", target / "storybook-index.raw.json")
        storybook.update(carried_forward=True, observed_revision=observed)
    regenerated = headers_in(target)
    known = {entry[0] for entry in vc.SNAPSHOT_TYPES.values()}
    unsupported = set(base_headers) - set(regenerated) - (known & {"endpoints.json"})
    if unsupported:
        raise ValueError("collector did not regenerate snapshot(s): " + ", ".join(sorted(unsupported)))
    return regenerated, storybook


def repin_catalog(path, target, document, impact):
    catalog = vc.read_json(path)
    changed = {source["ref"] for source in document["sources"] if source["classification"] == "changed"}
    carried = {source["ref"] for source in document["sources"]
               if source["kind"] == "storybook" and impact["storybook"]["carried_forward"]}
    catalog["revision"] = impact["head"]
    for key in ("edges", "nodes"):
        for item in catalog[key]:
            item["revision"] = impact["head"]
            if changed.intersection(item["evidence_refs"]):
                if item["status"] == "verified":
                    item.update(status="unknown", reason=f"evidence changed in {impact['base'][:7]}..{impact['head'][:7]}")
                item["verified_at"] = None
            elif item["status"] == "verified" and carried.intersection(item["evidence_refs"]):
                item["revision"] = impact["storybook"]["observed_revision"]
            elif item["status"] == "verified" and item["evidence_refs"]:
                item["verified_at"] = impact["batch_date"] + "T00:00:00Z"
    validate_shape(catalog, "trace_catalog")
    write_json(target, catalog)


def prepare_tree(root, out, snapshots, relative_snapshots, specs, impact, repo, policy, components):
    tree = out / "tree"
    shutil.copytree(snapshots, tree / relative_snapshots)
    if components:
        relative, spec = components
        write_json(tree / relative, spec)
    reviews = []
    glossary_bundle = None
    database = None
    for path, spec, document in specs:
        new_spec = dict(spec, revision=impact["head"], locators=[
            {key: value for key, value in source["new"].items() if key not in {"content_hash", "observed_revision"}}
            for source in document["sources"]
        ])
        relative = path.relative_to(root)
        write_json(tree / relative, new_spec)
        bundle = export_bundle(
            tree / relative, repo, snapshots, tree / ATLAS / "bundles" / path.name,
            collected_at=impact["batch_date"] + "T00:00:00Z", policy_path=policy,
        )
        if bundle["bundle_id"] == "glossary":
            glossary_bundle = bundle
        if bundle["bundle_id"] == "database":
            database = bundle
        catalog = ATLAS / "catalog" / path.name
        if (root / catalog).is_file():
            repin_catalog(root / catalog, tree / catalog, document, impact)
            checks = vc.validate_contracts(tree / ATLAS / "bundles" / path.name,
                                           catalog=tree / catalog, snapshots=snapshots)
            if checks.issues:
                raise ValueError("re-pinned catalog failed validation: " + ", ".join(checks.issues))

        if document["decision"] == "review":
            reviews.append((document, bundle))

    refs = index_refs(impact["documents"])
    for page in sorted((root / DOCS).rglob("*.mdx")):
        if page.is_relative_to(root / DOCS / LOG) or page.is_relative_to(root / DOCS / GLOSSARY_DIR):
            continue
        if database and page.is_relative_to(root / DATABASE_DIR):
            continue
        text = page.read_bytes().decode("utf-8")
        updated = repin_page(text, refs, impact["repository"], impact["base"], impact["head"], impact["batch_date"])
        if updated != text:
            target = tree / page.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(updated.encode("utf-8"))
    slugs = [change_summary(root, tree, impact, document, bundle, out) for document, bundle in reviews]
    if slugs:
        sync_log_navigation(root, tree, slugs)
    route_changes = []
    if database:
        _, route_changes = regenerate_database(repo, snapshots, database, tree, baseline=root)
    if glossary_bundle:
        source, = glossary_bundle["sources"]
        revision = glossary_bundle["revision"]
        raw = read_glossary_from_git(repo, revision, source["path"])
        files = render_glossary_files(
            parse_glossary(raw), repository=glossary_bundle["repository"], revision=revision,
            hub_pages=load_hub_pages(root / DOCS, overlay_dir=tree / DOCS), source_path=source["path"],
        )
        if issues := write_or_check(files, tree / DOCS / GLOSSARY_DIR, check=False):
            raise ValueError("glossary regeneration failed: " + ", ".join(issues))
    for path in tree.rglob("*"):
        if path.is_file():
            checked_relative(path.relative_to(tree).as_posix())
    return route_changes


def write_summary(out, impact, route_changes=()):
    lines = [
        f"# Docs sync · {impact['batch_date']} · {impact['decision']}",
        "",
        f"{impact['repository']} {impact['base'][:7]}..{impact['head'][:7]} · {len(impact['commits'])} commits",
        "",
    ]
    if impact["pr_numbers"]:
        lines.extend(["Merged PRs: " + ", ".join(f"#{pr}" for pr in impact["pr_numbers"]), ""])
    uncitable = set(impact.get("uncitable_paths", ()))
    uncitable.update(
        change[key] for changes in [impact["changed_paths"], *(c["paths"] for c in impact["commits"])]
        for change in changes for key in ("uncitable_old_path", "uncitable_new_path") if key in change
    )
    if uncitable:
        lines.extend([f"{len(uncitable)} uncitable non-UTF-8 path(s). See impact.json in the run artifact.", ""])
    for document in impact["documents"]:
        counts = Counter(source["classification"] for source in document["sources"])
        totals = ", ".join(f"{state}: {counts[state]}" for state in ("unchanged", "moved", "changed", "missing"))
        lines.append(f"- {document['doc_id']}: **{document['decision']}** · {totals}")
        for source in document["sources"]:
            if source["classification"] == "unchanged":
                continue
            current = source["new"] or source["old"]
            lines.append(f"  - {source['ref']}: {source['classification']} · {escape_text(current['locator'])}")
            if reason := source.get("hold_reason"):
                lines.append(f"    - {escape_text(reason)}")
        if document["decision"] == "hold":
            lines.append("  - A maintainer must re-pin this document by hand.")
    if inputs := database_input_changes(impact):
        lines.extend(["", f"Database reference inputs changed ({len(inputs)} paths). See changed_paths in impact.json."])
    if route_changes:
        lines.extend(["", "Database route use changed. See the usage sections of these schema pages.", ""])
        for table, route, change in route_changes:
            schema, name = table.split(".")
            lines.append(f"- {schema}.mdx § {name}-api · {escape_text(route)} · {change}")
    if impact["storybook"]["carried_forward"]:
        lines.extend(["", f"Storybook index carried forward from {impact['storybook']['observed_revision'][:7]}. "
                      "Story IDs were not re-verified at head."])
    lines.extend(["", "no model call during inspection", ""])
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def inspect(repo, repository, head, root, out, batch_date):
    if date.fromisoformat(batch_date).isoformat() != batch_date:
        raise ValueError("batch date must use YYYY-MM-DD")
    if out.exists() and (not out.is_dir() or out.is_symlink() or any(out.iterdir())):
        raise ValueError("output directory must be new or empty")
    policy = root / "automation/policy/sources.json"
    _, allowlist = load_policy(policy)
    if vc.repository_key(repository) not in allowlist:
        raise ValueError("repository is not on the source allowlist")
    head = verify_commit_exists(repo, head)
    relative_snapshots = ATLAS / "snapshots" / repository.split("/")[1]
    base_dir = root / relative_snapshots
    base_headers = headers_in(base_dir)
    if not base_headers or {vc.repository_key(h["repository"]) for h in base_headers.values()} != {repository.lower()}:
        raise ValueError("committed snapshot headers do not match the repository")
    revisions = {h["revision"].lower() for h in base_headers.values()}
    if len(revisions) != 1:
        raise ValueError("committed snapshot headers disagree on the base revision")
    base = verify_commit_exists(repo, revisions.pop())
    if git(repo, "merge-base", "--is-ancestor", base, head, check=False):
        raise ValueError("snapshot base is not an ancestor of head")
    if git(repo, "merge-base", "--is-ancestor", head, "refs/remotes/origin/main", check=False):
        raise ValueError("head is not an ancestor of checkout origin/main")

    changes = changed_paths(repo, base, head)
    renames = {change["old_path"]: change["new_path"] for change in changes
               if change["status"].startswith("R") and change["old_path"] and change["new_path"]}
    commits = range_commits(repo, base, head)
    before = snapshot_set(base_dir, base_headers)
    uncitable_paths = set()
    head_blobs = read_tree_blobs(repo, head, uncitable_paths=uncitable_paths)
    base_blobs = head_blobs if base == head else read_tree_blobs(repo, base)
    if views := before.get("db_view"):
        views["unresolved_view_changes"] = with_legacy_view_hashes(
            views["unresolved_view_changes"], base_blobs, repository, base,
        )
    components = component_spec(root, base_headers, repository, base, head, head_blobs, renames)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sync-", dir=out.parent) as work:
        work = Path(work)
        snapshots = work / "snapshots"
        head_headers, storybook = regenerate(repo, repository, head, base_dir, base_headers, snapshots, components)
        after = snapshot_set(snapshots, head_headers)
        specs, documents = [], []
        for path in sorted((root / ATLAS / "specs").glob("*.json")):
            relative = checked_relative(path.relative_to(root).as_posix())
            if components and relative == components[0]:
                continue
            spec = vc.read_json(path)
            validate_shape(spec, "bundle_spec")
            if vc.repository_key(spec["repository"]) != vc.repository_key(repository):
                continue
            if spec["revision"].lower() != base:
                raise ValueError(f"spec {path.name} revision does not match the snapshot base")
            sources = [analyze_source(repo, loc, repository, base, head, base_blobs, head_blobs,
                                      renames, before, after) for loc in spec["locators"]]
            states = {source["classification"] for source in sources}
            decision = "hold" if "missing" in states else "review" if "changed" in states else "unaffected"
            document = dict(doc_id=spec["target_doc_id"], decision=decision, sources=sources)
            documents.append(document)
            specs.append((path, spec, document))

        impact = {
            "batch_date": batch_date, "repository": repository, "base": base, "head": head,
            "commits": commits, "changed_paths": changes,
            "pr_numbers": sorted({pr for commit in commits for pr in commit["pr_numbers"]}),
            "documents": documents, "storybook": storybook,
        }
        decision = impact["decision"] = batch_decision(impact)
        removed = sorted(set(base_headers) - set(head_headers)) if decision == "publish" else []
        impact["remove_paths"] = [(relative_snapshots / filename).as_posix() for filename in removed]
        impact["input_hash"] = input_hash(impact)
        if uncitable_paths:
            impact["uncitable_paths"] = sorted(uncitable_paths)
        validate_impact(impact)
        result = work / "result"
        result.mkdir()
        route_changes = []
        if decision == "publish":
            repin_platform_model(root, result / "tree", impact, repo, base_blobs, head_blobs, renames)
            route_changes = prepare_tree(root, result, snapshots, relative_snapshots, specs,
                                         impact, repo, policy, components)
            old_snapshots = snapshot_directory(result, impact, "old")
            shutil.copytree(base_dir, old_snapshots)
            if views := before.get("db_view"):
                # The pre-send check has no platform checkout. Give it the legacy hashes verified at the base.
                recorded = old_snapshots / vc.SNAPSHOT_TYPES["db_view"][0]
                data = vc.read_json(recorded)
                unresolved = list(views["unresolved_view_changes"])
                if data.get("unresolved", []) != unresolved:
                    recorded.write_text(dump_json(dict(data, unresolved=unresolved)), encoding="utf-8")
            for document in documents:
                if document["decision"] == "review":
                    write_excerpts(result, document, before, after, base_blobs, head_blobs)
        write_json(result / "impact.json", impact)
        write_summary(result, impact, route_changes)
        result.rename(out)
    return impact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo-dir", "hub-root", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("repository", "head", "batch-date"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--github-output", type=Path, help="Emit the inspect manifest digest as a job output")
    args = parser.parse_args()
    try:
        impact = inspect(args.repo_dir, args.repository, args.head, args.hub_root, args.out, args.batch_date)
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as output:
                print(f"manifest_digest={manifest_digest(impact)}", file=output)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        print(f"inspect failed: {one_line(str(exc))}", file=sys.stderr)
        return 2
    print(f"{impact['decision']}: {args.out / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
