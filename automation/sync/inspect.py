"""Inspect a merged platform revision and prepare a deterministic docs artifact."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import yaml

from automation.collectors._git import read_tree_blobs, verify_commit_exists
from automation.collectors.bundle import export_bundle, load_policy, vc
from automation.collectors.db_schema import regenerate as regenerate_database
from automation.collectors.db_schema_docs import DOC_DIR as DATABASE_DIR
from automation.collectors.glossary import (
    GLOSSARY_DIR, load_hub_pages, parse_glossary, read_glossary_from_git, render_glossary_files, glossary_statuses, apply_glossary_statuses, write_or_check,
)
from automation.collectors.snapshot import collect_snapshots, dump_json
from automation.published import published_tree
from automation.render import escape_text, one_line, validate_shape
from automation.sync.artifacts import (
    ATLAS, batch_decision, checked_relative, database_input_changes, document_decision, input_hash, prop_ref,
    validate_impact, write_json,
)
from automation.sync.evidence import manifest_digest, snapshot_directory, write_excerpts
from automation.sync.inputs import analyze_source, changed_paths, git, range_commits, source_locator, with_legacy_view_hashes
from automation.sync.likec4 import repin_platform_model, repin_url
from automation.sync.page_evidence import PageSource, catalog_evidence
from automation.sync.pages import (
    DOCS, LOG, batch_demotion_log, change_summary, demotion_lines, index_refs, repin_page,
    sync_log_navigation,
)
from automation.verification import record_demotion
from scripts.validate_docs import SourceResolver, extract_mdx, is_hidden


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


def added_prop_sources(locators, snapshots, doc_id):
    cited = {(loc["component"], loc["prop"]) for loc in locators if loc["kind"] == "component_prop"}
    if not cited:
        return []
    components = {component for component, _ in cited}
    refs = {loc["ref"] for loc in locators}
    entries = snapshots.get("component_prop", {}).get("entries", {})
    additions = []
    for component, prop in sorted(entries.keys() - cited):
        if component not in components:
            continue
        ref = prop_ref(component, prop)
        if ref in refs:
            raise ValueError(f"{doc_id}: generated component prop ref collides: {ref}")
        refs.add(ref)
        entry = entries[component, prop]
        locator = dict(ref=ref, kind="component_prop", component=component, prop=prop)
        additions.append(dict(locator, locator=source_locator(locator, snapshots, entry),
                              content_hash=vc.canonical_json_hash(entry)))
    return additions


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


def repin_catalog(root, relative, target, document, impact, prior, prior_bundle, before, after, demotions):
    catalog = vc.read_json(root / relative)
    sources = {source["ref"]: source for source in document["sources"]}
    affected = {
        ref for ref, source in sources.items()
        if (old_evidence := catalog_evidence(source["old"], *before)) is None
        or old_evidence != catalog_evidence(source["new"], *after)
    }
    recorded = {source["ref"]: source for source in prior_bundle["sources"]} if prior_bundle else {}
    catalog["revision"] = impact["head"]
    for key in ("edges", "nodes"):
        old_items = {item["id"]: item for item in prior[key]} if prior else {}
        for item in catalog[key]:
            old = old_items.get(item["id"])
            refs = item["evidence_refs"]
            verified = item["status"] == "verified"
            valid = verified and old == item and bool(refs)
            if valid:
                try:
                    valid = datetime.fromisoformat(item["verified_at"]).tzinfo is not None
                except (TypeError, ValueError):
                    valid = False
            if valid:
                valid = all(ref in recorded and ref in sources and
                            recorded[ref]["content_hash"] == sources[ref]["old"]["content_hash"] for ref in refs)
            if valid:
                valid = any(item["revision"] == recorded[ref].get("observed_revision", recorded[ref]["revision"])
                            for ref in refs)
            changed = bool(affected.intersection(refs))
            item["revision"] = impact["head"]
            if verified and (changed or not valid):
                reason = (f"evidence changed in {impact['base'][:7]}..{impact['head'][:7]}" if changed
                          else "no valid prior verification for this catalog claim")
                item.update(status="unknown", reason=reason, verified_at=None)
                report_refs = affected.intersection(refs) if changed and valid else refs
                citations = []
                for ref in report_refs:
                    source = sources.get(ref, {})
                    locators = [entry["locator"] for key in ("old", "new") if (entry := source.get(key))]
                    citations.append(f"{ref}: " + " → ".join(dict.fromkeys(locators)) if locators else ref)
                record_demotion(demotions, relative, {reason: citations}, claim_id=item["id"])
            elif old and old["status"] == "verified" and not verified:
                record_demotion(demotions, relative, {"published catalog claim status changed": [
                    recorded.get(ref, {}).get("locator", ref) for ref in old["evidence_refs"]
                ]}, claim_id=item["id"])
            elif changed:
                item["verified_at"] = None
            elif verified and impact["storybook"]["carried_forward"] and any(
                    sources[ref]["kind"] == "storybook" for ref in refs):
                item["revision"] = impact["storybook"]["observed_revision"]
    validate_shape(catalog, "trace_catalog")
    write_json(target, catalog)


def optional_text(path):
    return path.read_bytes().decode("utf-8") if path.is_file() else None


def optional_json(path):
    text = optional_text(path)
    return json.loads(text) if text else None


def inspect_pages(root, published, tree, specs, impact, base_blobs, head_blobs, *,
                  diagram=None, relocate_diagram=None):
    report_only = tree is None
    old_resolver, new_resolver = SourceResolver(published), SourceResolver(root)
    if tree:
        new_resolver.atlas = tree / ATLAS
    if diagram is not None:
        new_resolver.diagram_models["platform"] = diagram
    bundles = {}
    for path, spec, document in specs:
        relative = ATLAS / "bundles" / path.name
        old = optional_json(published / relative)
        if old and any(old.get(key) != spec[key] for key in ("bundle_id", "repository", "revision")):
            old = None
        new = vc.read_json(tree / relative) if tree else None
        bundles[path.stem] = old, new, index_refs([document])
    unbound = {}
    ambiguous = set()
    for _, _, refs in bundles.values():
        for key, match in refs.items():
            if key in unbound and unbound[key] != match:
                ambiguous.add(key)
            unbound[key] = match
    for key in ambiguous:
        del unbound[key]
    texts, paths = {}, []
    for page in sorted((root / DOCS).rglob("*.mdx")):
        relative = page.relative_to(root)
        if (relative.is_relative_to(DOCS / LOG) or relative.is_relative_to(DOCS / GLOSSARY_DIR)
                or relative.is_relative_to(DATABASE_DIR) or is_hidden(relative.relative_to(DOCS))):
            continue
        text = page.read_bytes().decode("utf-8")
        if "source_repository" not in text and "<SourceRef" not in text:
            continue
        paths.append(relative)
        prior = optional_text(published / relative)
        texts[relative] = text, prior
    unique = dict.fromkeys(text for pair in texts.values() for text in pair if text is not None)
    parsed = dict(zip(unique, extract_mdx(list(unique)))) if unique else {}
    demotions, unresolved_diagrams = [], []
    for relative in paths:
        text, prior = texts[relative]
        page = PageSource(text, parsed[text])
        baseline = PageSource(prior, parsed[prior]) if prior is not None else None
        old, new, refs = bundles.get(page.fields.get("feature_bundle"), (None, None, unbound))
        updated, changes, diagram_issues = repin_page(
            page, baseline, relative, refs, impact, (old_resolver, old, base_blobs), (new_resolver, new, head_blobs),
            relocate_diagram=relocate_diagram, report_only=report_only,
        )
        if report_only:
            if locators := changes.get("citation could not be resolved"):
                record_demotion(demotions, relative, {"citation could not be resolved (batch held)": locators})
            continue
        record_demotion(demotions, relative, changes)
        if diagram_issues:
            unresolved_diagrams.append({"page": relative.as_posix(), "citations": diagram_issues})
        if updated != text:
            target = tree / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(updated.encode("utf-8"))
    if unresolved_diagrams:
        impact["unresolved_diagram_evidence"] = unresolved_diagrams
    return demotions


def prepare_tree(root, published, out, snapshots, relative_snapshots, specs, impact, repo, policy, components,
                 before, after, base_blobs, head_blobs, *, diagram=None, relocate_diagram=None):
    tree = out / "tree"
    shutil.copytree(snapshots, tree / relative_snapshots)
    if components:
        relative, spec = components
        write_json(tree / relative, spec)
    reviews = []
    demotions = []
    glossary_bundle = None
    database = None
    for relative, spec, document in specs:
        new_spec = dict(spec, revision=impact["head"], locators=[
            {key: value for key, value in source["new"].items() if key not in {"content_hash", "observed_revision"}}
            for source in document["sources"]
        ])
        new_spec["locators"].extend(
            dict({key: value for key, value in source.items() if key != "content_hash"},
                 repository=impact["repository"], revision=impact["head"])
            for source in document.get("added_sources", ())
        )
        write_json(tree / relative, new_spec)
        bundle = export_bundle(
            tree / relative, repo, snapshots, tree / ATLAS / "bundles" / relative.name,
            collected_at=impact["batch_date"] + "T00:00:00Z", policy_path=policy,
        )
        if bundle["bundle_id"] == "glossary":
            glossary_bundle = bundle
        if bundle["bundle_id"] == "database":
            database = bundle
        catalog = ATLAS / "catalog" / relative.name
        if (root / catalog).is_file():
            prior = optional_json(published / catalog)
            prior_bundle = optional_json(published / ATLAS / "bundles" / relative.name)
            if prior and any(prior.get(key) != spec[key] for key in ("bundle_id", "repository", "revision")):
                prior = None
            repin_catalog(root, catalog, tree / catalog, document, impact, prior, prior_bundle,
                          (before, base_blobs), (after, head_blobs), demotions)
            checks = vc.validate_contracts(tree / ATLAS / "bundles" / relative.name,
                                           catalog=tree / catalog, snapshots=snapshots)
            if checks.issues:
                raise ValueError("re-pinned catalog failed validation: " + ", ".join(checks.issues))

        if document["decision"] == "review":
            reviews.append((document, bundle))

    demotions.extend(inspect_pages(root, published, tree, specs, impact, base_blobs, head_blobs,
                                  diagram=diagram, relocate_diagram=relocate_diagram))
    route_changes = []
    if database:
        _, route_changes = regenerate_database(repo, snapshots, database, tree, baseline=published, directory_baseline=True, demotions=demotions)
    if glossary_bundle:
        glossary_sources = [source for source in glossary_bundle["sources"] if source["ref"] == "glossary-md"]
        if len(glossary_sources) != 1:
            raise ValueError("glossary bundle must contain exactly one glossary-md source")
        source = glossary_sources[0]
        if source["kind"] != "git" or "start_line" in source or "end_line" in source:
            raise ValueError("glossary-md must be a whole-file git source")
        revision = glossary_bundle["revision"]
        parsed = parse_glossary(read_glossary_from_git(repo, revision, source["path"]))
        options = dict(repository=glossary_bundle["repository"], revision=revision,
                       bundle_id=glossary_bundle["bundle_id"], source_path=source["path"])
        blobs = {impact["base"]: base_blobs, revision: head_blobs}
        statuses = glossary_statuses(published, render_glossary_files(parsed, **options), glossary_bundle,
                                     lambda pin, path: blobs[pin][path].data, demotions=demotions)
    if demotions:
        impact["page_demotions"] = sorted(demotions, key=lambda item: (item["page"], item.get("claim_id", ""), item["reason"]))
    slugs = [change_summary(root, tree, impact, document, bundle, out) for document, bundle in reviews]
    if demotions and not slugs:
        slugs.append(batch_demotion_log(root, tree, impact))
    if slugs:
        sync_log_navigation(root, tree, slugs)
    if glossary_bundle:
        files = render_glossary_files(parsed, hub_pages=load_hub_pages(root / DOCS, overlay_dir=tree / DOCS), **options)
        apply_glossary_statuses(files, statuses)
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
        if additions := document.get("added_sources"):
            lines.append("  - 추가된 근거")
            lines.extend(f"    - {source['ref']} · {escape_text(source['locator'])}" for source in additions)
        if document["decision"] == "hold":
            lines.append("  - A maintainer must re-pin this document by hand.")
    if inputs := database_input_changes(impact):
        lines.extend(["", f"Database reference inputs changed ({len(inputs)} paths). See changed_paths in impact.json."])
    if route_changes:
        lines.extend(["", "Database route use changed. See the usage sections of these schema pages.", ""])
        for table, route, change in route_changes:
            schema, name = table.split(".")
            lines.append(f"- {schema}.mdx § {name}-api · {escape_text(route)} · {change}")
    if demotions := impact.get("page_demotions"):
        lines.extend(["", "## Pages and claims requiring review", "", *demotion_lines(demotions)])
    if demotions := impact.get("diagram_demotions"):
        lines.extend(["", "## LikeC4 elements requiring review", ""])
        for item in demotions:
            views = ", ".join(f"platform/{view}" for view in item["views"])
            lines.append(f"- {escape_text(item['element'])} · {escape_text(views)}")
            for citation in item["citations"]:
                lines.append(f"  - {escape_text(citation['old'])} → {escape_text(citation['new'])}")
    if unresolved := impact.get("unresolved_diagram_evidence"):
        lines.extend(["", "## Outstanding LikeC4 evidence", ""])
        for item in unresolved:
            lines.append(f"- {escape_text(item['page'])}")
            lines.extend(f"  - {escape_text(locator)}" for locator in item["citations"])
    if impact["storybook"]["carried_forward"]:
        lines.extend(["", f"Storybook index carried forward from {impact['storybook']['observed_revision'][:7]}. "
                      "Story IDs were not re-verified at head."])
    lines.extend(["", "no model call during inspection", ""])
    (out / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def inspect(repo, repository, head, root, out, batch_date, *, directory_baseline=False, github_output=None):
    with published_tree(root, allow_directory=directory_baseline) as (published, hub_sha):
        impact = inspect_batch(repo, repository, head, root, published, out, batch_date, bind_new_props=True)
    if github_output:
        with github_output.open("a", encoding="utf-8") as output:
            print(f"manifest_digest={manifest_digest(impact)}", file=output)
            if hub_sha:
                print(f"hub_sha={hub_sha}", file=output)
    return impact


def inspect_batch(repo, repository, head, root, published, out, batch_date, *,
                  spec_root=None, on_inspected=None, bind_new_props=False):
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
    base_dir = published / relative_snapshots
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
    components = component_spec(published, base_headers, repository, base, head, head_blobs, renames)
    spec_root = root if spec_root is None else spec_root
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sync-", dir=out.parent) as work:
        work = Path(work)
        snapshots = work / "snapshots"
        head_headers, storybook = regenerate(repo, repository, head, base_dir, base_headers, snapshots, components)
        after = snapshot_set(snapshots, head_headers)
        specs, documents = [], []
        for path in sorted((spec_root / ATLAS / "specs").glob("*.json")):
            relative = checked_relative(path.relative_to(spec_root).as_posix())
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
            doc_id = spec["target_doc_id"]
            additions = added_prop_sources(spec["locators"], after, doc_id) if bind_new_props else []
            document = dict(doc_id=doc_id, decision=document_decision(sources, additions), sources=sources)
            if additions:
                document["added_sources"] = additions
            documents.append(document)
            specs.append((relative, spec, document))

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
            diagram = repin_platform_model(root, result / "tree", impact, repo, base_blobs, head_blobs, renames)

            def relocate_diagram(url):
                updated, _ = repin_url(url, impact, repo, base_blobs, head_blobs, renames)
                return updated

            route_changes = prepare_tree(root, published, result, snapshots, relative_snapshots, specs,
                                         impact, repo, policy, components, before, after, base_blobs, head_blobs,
                                         diagram=diagram, relocate_diagram=relocate_diagram)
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
        elif decision == "hold":
            if demotions := inspect_pages(root, published, None, specs, impact, base_blobs, head_blobs):
                impact["page_demotions"] = demotions
        validate_impact(impact)
        write_json(result / "impact.json", impact)
        write_summary(result, impact, route_changes)
        result.rename(out)
        if on_inspected is not None:
            on_inspected(impact, specs, base_dir, before, base_blobs)
    return impact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo-dir", "hub-root", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("repository", "head", "batch-date"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument("--github-output", type=Path, help="Emit the inspect manifest digest as a job output")
    parser.add_argument("--directory-baseline", action="store_true",
                        help="Use a trusted fixture directory when Hub Git metadata is absent")
    args = parser.parse_args()
    try:
        impact = inspect(args.repo_dir, args.repository, args.head, args.hub_root, args.out, args.batch_date,
                         directory_baseline=args.directory_baseline, github_output=args.github_output)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        print(f"inspect failed: {one_line(str(exc))}", file=sys.stderr)
        return 2
    print(f"{impact['decision']}: {args.out / 'summary.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
