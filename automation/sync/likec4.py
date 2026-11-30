"""Re-pin the shared platform model alongside the pages that embed it."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from posixpath import normpath
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from automation.sync.artifacts import PLATFORM_MODEL, check_location
from automation.sync.inputs import git_impact
from automation.sync.pages import DOCS
from scripts.source_refs import git_fields
from scripts.validate_docs import (
    JSX_NODES, ROOT, SOURCE_LINES, diagram_git_ref, diagram_nodes, export_diagram_model, extract_mdx, is_hidden,
    literal_attributes, mdx_nodes,
)


def platform_views(root):
    pages = [
        path.read_text(encoding="utf-8") for path in sorted((root / DOCS).rglob("*.mdx"))
        if not is_hidden(path.relative_to(root / DOCS))
    ]
    views = set()
    for page in extract_mdx(pages):
        if "error" in page:
            raise ValueError(f"MDX evidence parse error: {page['error']}")
        for node in mdx_nodes(page["tree"]):
            if node["type"] in JSX_NODES and node.get("name") == "LikeC4":
                attrs = literal_attributes(node)
                if attrs.get("model") == "platform":
                    views.add(attrs["viewId"])
    return sorted(views)


def repin_url(url, impact, repo, base_blobs, head_blobs, renames):
    try:
        original = urlsplit(url)
        host = unquote(original.hostname or "").rstrip(".").lower()
        parts = normpath(unquote(original.path)).strip("/").split("/")
        repository = "/".join(parts[:2]).lower()
        # Check ownership before demanding a SHA. Only this repository moves with the batch.
        if host == "github.com" and len(parts) >= 2 and repository != impact["repository"].lower():
            return url, False
        fields = diagram_git_ref(url)
        if fields["rev"] != impact["base"]:
            raise ValueError(f"citation does not match the base revision {impact['base']}")
        locator = {"ref": url, "path": fields["path"]}
        if "lines" in fields:
            lines = SOURCE_LINES.fullmatch(fields["lines"])
            if lines is None:
                raise ValueError("invalid citation line range")
            locator["start_line"] = int(lines[1])
            if lines[2]:
                locator["end_line"] = int(lines[2])
        old_hash, new_hash, relocated = git_impact(repo, locator, base_blobs, head_blobs, renames)
        if new_hash is None:
            raise ValueError("citation is missing at the new revision")
    except ValueError as exc:
        raise ValueError(f"LikeC4 {PLATFORM_MODEL}: cannot re-pin {url}: {exc}") from exc

    head = impact["head"]
    new_fields = git_fields(dict(relocated, repository=fields["repo"], revision=head))
    path = f"/{fields['repo']}/blob/{head}/{quote(new_fields['path'])}"
    return urlunsplit(original._replace(path=path, fragment=new_fields.get("lines", ""))), old_hash != new_hash


def repin_platform_model(root, tree, impact, repo, base_blobs, head_blobs, renames):
    path = root / PLATFORM_MODEL
    if not path.exists() or impact["base"] == impact["head"]:
        return
    check_location(path)
    views = platform_views(root)
    if not views:
        return

    data = export_diagram_model(path.parent, "platform")
    replacements, checked, expected, demotions = {}, {}, {}, {}
    for view in views:
        for node, model_ref, links, verified in diagram_nodes(data, "platform", view):
            if verified and not links:
                raise ValueError(f"LikeC4 platform/{view}: verified node {node} needs a pinned GitHub blob link")
            if verified:
                expected[view, node] = model_ref, set()
            for url in links:
                # The page comparison reports unresolved optional links. Verified links still hold the batch.
                try:
                    if url not in checked:
                        checked[url] = repin_url(url, impact, repo, base_blobs, head_blobs, renames)
                except ValueError:
                    if verified:
                        raise
                    continue
                updated, changed = checked[url]
                if changed:
                    if not verified:
                        continue
                    if model_ref is None:
                        raise ValueError(f"LikeC4 platform/{view}: cannot demote verified node {node} without a model reference")
                    demotions.setdefault(model_ref, {})[url] = updated
                if verified:
                    expected[view, node][1].add(updated)
                if updated != url and model_ref is not None:
                    replacements.setdefault(model_ref, {})[url] = updated

    script = ROOT / "apps/docs/scripts/repin-likec4.mjs"
    result = subprocess.run(
        ["node", str(script), str(path.resolve())],
        input=json.dumps({"replacements": replacements, "demote": sorted(demotions)}).encode(),
        capture_output=True, check=False,
    )
    if result.returncode:
        raise ValueError(f"LikeC4 {PLATFORM_MODEL}: link rewrite failed: {result.stderr.decode().strip()}")

    # Export the staged model with the same gate used at publication. A link
    # supplied indirectly or outside the managed file still has to advance.
    with tempfile.TemporaryDirectory() as scratch:
        projected = Path(scratch)
        model = projected / PLATFORM_MODEL
        shutil.copytree(path.parent, model.parent)
        model.write_bytes(result.stdout)
        data = export_diagram_model(model.parent, "platform")
        actual = {(view, node): (set(links), verified)
                  for view in views for node, _, links, verified in diagram_nodes(data, "platform", view)}
        for (view, node), (model_ref, urls) in expected.items():
            actual_urls, verified = actual.get((view, node), (set(), False))
            if actual_urls != urls:
                missing = sorted(urls - actual_urls)
                detail = ", ".join(missing) if missing else "unexpected verified links"
                raise ValueError(f"LikeC4 platform/{view}: could not re-pin verified node {node}: {detail}")
            if model_ref in demotions:
                status = data["elements"].get(model_ref, {}).get("metadata", {}).get("evidenceStatus")
                if verified or status != "unknown":
                    raise ValueError(f"LikeC4 platform/{view}: could not demote verified node {node}")
        if {key for key, (_, verified) in actual.items() if verified} != {
            key for key, (model_ref, _) in expected.items() if model_ref not in demotions
        }:
            raise ValueError("LikeC4 platform: verified nodes changed during re-pin")

    if demotions:
        impact["diagram_demotions"] = [
            {"element": element,
             "views": sorted(view for view, entry in data["views"].items()
                             if any(node.get("modelRef") == element for node in entry["nodes"])),
             "citations": [{"old": old, "new": new} for old, new in sorted(citations.items())]}
            for element, citations in sorted(demotions.items())
        ]

    if result.stdout != path.read_bytes():
        target = tree / PLATFORM_MODEL
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result.stdout)
    return data
