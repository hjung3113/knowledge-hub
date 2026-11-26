#!/usr/bin/env python3
"""Offline checks for the docs file set, proposal schema, links and evidence."""
from __future__ import annotations

import html
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from posixpath import normpath
from urllib.parse import parse_qs, unquote, urlsplit

from source_refs import defining_git, git_fields, git_ref_key
from validate_contracts import FEATURE_SLUG, read_json, read_snapshot, repository_key

ROOT = Path(__file__).resolve().parents[1]
MDX_ROOT = ROOT / "apps/docs/content/docs"
SYNC_LOG = Path("decisions-operations/sync-log")
SCHEMA = ROOT / "apps/agent/contracts/doc_proposal.schema.json"
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\n]*)$")
BLOCK_QUOTES = re.compile(r"^(?: {0,3}>[ \t]?)*")
LIST_MARKER = re.compile(r"^([ ]*)(?:[-+*]|[0-9]{1,9}[.)])[ \t]{1,4}(?=\S)")
INLINE_CODE = re.compile(r"(?<!`)`+(?!`)")
SPAN_BOUNDARY = re.compile(
    r"\n[ \t]*(?:\n|#{1,6}(?:\s|$)|[<>{]|(?:import|export)(?:\s|[{'\x22*])"
    r"|(?:[-+*]|[0-9]{1,9}[.)])[ \t]|(?:=+|-+|(?:_[ \t]*){3,})[ \t]*(?:\n|$))"
)
# Preserve the destination while skipping optional Markdown link titles.
DESTINATION = r"""(?:<([^<>\n]*)>|((?:\\.|[^\s()<>]|\((?:\\.|[^()\\\n])*\))+))"""
LINK_TITLE = r"""(?:[ \t\n]+(?:"[^"\n]*"|'[^'\n]*'|\([^()\n]*\)))?"""
LINK_END = re.compile(LINK_TITLE + r"[ \t\n]*\)")
LINK_START = re.compile(r"\([ \t]*(?:\n[ \t]*)?")
ANGLE_DESTINATION = re.compile(r"<((?:\\.|[^<>\n])*)>")
LINK_DEFINITION = re.compile(
    r"(?m)^ {0,3}\[[^\]\n]+\]:[ \t]*(?:\n[ \t]*)?" + DESTINATION + LINK_TITLE + r"[ \t]*$"
)
ATX_HEADING = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+|$)(.*)$")
SETEXT_UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
SOURCE_LINES = re.compile(r"L([1-9][0-9]*)(?:-L([1-9][0-9]*))?")
STORYBOOK_REPOSITORY = "hjung3113/analytics-platform"


def strip_fences(text: str) -> str:
    lines = []
    opener = ""
    quote_depth = list_indent = 0
    fence_container = (0, 0)
    for line in re.split(r"\r\n|\n|\r", text):
        quote_prefix = BLOCK_QUOTES.match(line)[0]
        depth = quote_prefix.count(">")
        content = line[len(quote_prefix):]
        indent = len(content) - len(content.lstrip(" "))
        if opener:
            fence_depth, fence_indent = fence_container
            if depth == fence_depth and (not content.strip() or indent >= fence_indent):
                match = FENCE.fullmatch(content[fence_indent:])
                if match and match[1].startswith(opener) and not match[2].strip():
                    opener = ""
                lines.append("")
                continue
            opener = ""
        if depth != quote_depth:
            quote_depth, list_indent = depth, 0
        if marker := LIST_MARKER.match(content):
            list_indent = marker.end()
            content_indent = list_indent
        elif indent >= list_indent:
            content_indent = list_indent
        else:
            content_indent = 0
            if content.strip():
                list_indent = 0
        match = FENCE.fullmatch(content[content_indent:])
        if match and (match[1][0] == "~" or "`" not in match[2]):
            opener = match[1]
            fence_container = (depth, content_indent)
            lines.append("")
        else:
            lines.append(line)
    return "\n".join(lines)


def escaped(text: str, offset: int) -> bool:
    start = offset
    while start and text[start - 1] == "\\":
        start -= 1
    return (offset - start) % 2 == 1


def code_span_end(text: str, opener: re.Match) -> re.Match | None:
    boundary = SPAN_BOUNDARY.search(text, opener.end())
    end = boundary.start() if boundary else len(text)
    for closer in INLINE_CODE.finditer(text, opener.end(), end):
        if closer[0] == opener[0]:
            return closer
    return None


def strip_inline_code(text: str, *, keep_code_text: bool = False) -> str:
    output = []
    start = 0
    while opener := INLINE_CODE.search(text, start):
        closer = None if escaped(text, opener.start()) else code_span_end(text, opener)
        output.append(text[start:opener.start()])
        if closer is None:
            output.append(opener[0])
            start = opener.end()
        else:
            if keep_code_text:
                output.append(text[opener.end():closer.start()])
            start = closer.end()
    output.append(text[start:])
    return "".join(output)


def inline_destination(text: str, offset: int) -> str | None:
    start = LINK_START.match(text, offset)
    if start is None:
        return None
    offset = start.end()
    if angle := ANGLE_DESTINATION.match(text, offset):
        return angle[1] if LINK_END.match(text, angle.end()) else None
    depth = 0
    for index in range(offset, len(text)):
        char = text[index]
        if escaped(text, index):
            continue
        if char.isspace() or (char == ")" and depth == 0):
            return text[offset:index] if depth == 0 and LINK_END.match(text, index) else None
        if char in "<>":
            return None
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
    return None


def markdown_links(text: str):
    depth = 0
    for bracket in re.finditer(r"[\[\]]|\n[ \t]*\n", text):
        if escaped(text, bracket.start()):
            continue
        if bracket[0] == "[":
            depth += 1
        elif bracket[0] == "]" and depth:
            depth -= 1
            if (href := inline_destination(text, bracket.end())) is not None:
                yield html.unescape(re.sub(r"\\([()<>])", r"\1", href))
        elif bracket[0] != "]":
            depth = 0
    for match in LINK_DEFINITION.finditer(text):
        href = match[1] if match[1] is not None else match[2]
        yield html.unescape(re.sub(r"\\([()<>])", r"\1", href))


def github_slug(heading: str) -> str:
    """Lowercase heading text, keep Unicode letters/numbers/marks, and hyphenate spaces."""
    return "".join(
        "-" if char == " " else char
        for char in heading.lower()
        if char in " -" or (
            unicodedata.category(char)[0] in "LM"
            or unicodedata.category(char) in {"Nd", "Nl", "Pc"}
        )
    )


def heading_slugs(text: str) -> set[str]:
    headings = []
    paragraph = []
    reference_links = re.compile(r"\[([^\]]+)\](?:\([^)]*\)|\[[^\]]*\])")
    for line in strip_fences(text).split("\n"):
        match = ATX_HEADING.match(line)
        if match:
            headings.append(re.sub(r"[ \t]+#+[ \t]*$", "", match[1]).strip())
            paragraph.clear()
        elif SETEXT_UNDERLINE.fullmatch(line) and paragraph:
            headings.append(" ".join(paragraph))
            paragraph.clear()
        elif not line.strip() or line.startswith((" ", ">", "-", "*", "+", "|", "[")):
            paragraph.clear()
        else:
            paragraph.append(line.strip())
    slugs = set()
    for heading in headings:
        heading = reference_links.sub(r"\1", heading)
        heading = strip_inline_code(heading, keep_code_text=True)
        heading = html.unescape(re.sub(r"</?[A-Za-z][^>]*>", "", heading))
        # Delimiters render as formatting, while intra-word underscores are literal.
        heading = re.sub(r"(?<!\w)(_+)(\S.*?\S|\S)\1(?!\w)", r"\2", heading)
        base = github_slug(heading)
        slug, suffix = base, 0
        while slug in slugs:
            suffix += 1
            slug = f"{base}-{suffix}"
        slugs.add(slug)
    return slugs


def validate_repo_links(root: Path = ROOT) -> list[str]:
    pages = {root / "README.md", root / "AGENTS.md", *(root / "docs").rglob("*.md")}
    apps = root / "apps"
    # Restrict traversal to project files and avoid npm and generated output.
    for parent, subdirectories, files in apps.walk():
        subdirectories[:] = [
            name for name in subdirectories
            if not name.startswith(".") and name not in {"node_modules", "dist", "out"}
        ]
        if "README.md" in files:
            pages.add(parent / "README.md")
    issues = []
    anchors = {}
    for page in sorted(pages):
        if not page.is_file():
            continue
        body = strip_inline_code(strip_fences(page.read_text(encoding="utf-8")))
        for href in markdown_links(body):
            try:
                url = urlsplit(href)
            except ValueError:
                issues.append(f"{page.relative_to(root)}: invalid link: {href}")
                continue
            if url.scheme or url.netloc or url.path.startswith("/"):
                continue
            target = (page.parent / unquote(url.path)).resolve() if url.path else page.resolve()
            label = page.relative_to(root)
            if not target.is_relative_to(root.resolve()) or not target.exists():
                issues.append(f"{label}: missing relative link target: {href}")
            elif url.fragment and target.suffix.lower() in {".md", ".markdown"} and target.is_file():
                if target not in anchors:
                    anchors[target] = heading_slugs(target.read_text(encoding="utf-8"))
                if unquote(url.fragment) not in anchors[target]:
                    issues.append(f"{label}: missing Markdown heading anchor: {href}")
    return issues


def reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


def symlinked_path(root: Path, anchor: Path) -> Path | None:
    """Return the first path from anchor (exclusive) to root (inclusive) that is a symlink."""
    root, anchor = root.absolute(), anchor.absolute()
    try:
        parts = root.relative_to(anchor).parts
    except ValueError:
        return root
    current = anchor
    for part in parts:
        current = current / part
        if current.is_symlink():
            return current
    return None


def is_hidden(relative: Path) -> bool:
    # Fumadocs' content globs (`**/*.mdx`, `**/meta.json`) skip dot entries, so they are never published.
    return any(part.startswith(".") for part in relative.parts)


NAVIGATION_PAGES = {
    Path("features/index.mdx"),
}
CLAIM_NODES = {"listItem", "tableRow"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
JSX_NODES = {"mdxJsxFlowElement", "mdxJsxTextElement"}
TAB_TAGS = {"Tabs", "Tab", "CodeBlockTabs", "CodeBlockTab"}
HIDDEN_ATTRIBUTES = {"hidden", "aria-hidden"}


def starts_claim(node):
    return (node["type"] in CLAIM_NODES or node["type"] == "heading"
            or node.get("name") in HEADING_TAGS or node.get("name") == "details")


def extract_mdx(sources: list[str]) -> list[dict]:
    """Use the Node gate's frontmatter and MDX parser for the entire batch."""
    parser = ROOT / "apps/docs/scripts/check-mdx.mjs"
    result = subprocess.run(
        ["node", str(parser), "--extract-evidence"], input=json.dumps(sources),
        capture_output=True, encoding="utf-8", check=False,
    )
    if result.returncode:
        raise ValueError(f"MDX evidence parser failed: {result.stderr.strip()}")
    pages = json.loads(result.stdout)
    if len(pages) != len(sources):
        raise ValueError("MDX evidence parser returned an unexpected page count")
    return pages


def mdx_nodes(node):
    yield node
    for child in node.get("children", []):
        yield from mdx_nodes(child)


def literal_attributes(node: dict, *, case_insensitive: bool = False) -> dict[str, str]:
    attrs = {}
    for attribute in node["attributes"]:
        name = attribute.get("name")
        if attribute["type"] != "mdxJsxAttribute" or not isinstance(attribute["value"], str):
            raise ValueError(f"{node['name']} requires quoted literal attributes")
        if case_insensitive:
            name = name.lower()
        if name in attrs:
            raise ValueError(f"duplicate {node['name']} attribute: {name}")
        attrs[name] = attribute["value"]
    return attrs


def feature_bundle_name(label: Path, page: dict) -> str | None:
    if "feature_bundle" not in page:
        return None
    name = page["feature_bundle"]
    if not isinstance(name, str) or FEATURE_SLUG.fullmatch(name) is None:
        raise ValueError("feature_bundle must be a lowercase feature slug")
    if label.parts[0] == "features" and label not in NAVIGATION_PAGES:
        feature = label.parts[1] if len(label.parts) >= 3 else label.stem
        if feature != name:
            raise ValueError(f"feature_bundle must match its feature route: {feature}")
    return name


def platform_file_url(value: str) -> bool:
    # Normalize URL spellings that resolve to the same GitHub repository and route.
    url = urlsplit(value.replace("\\", "/"))
    if unquote(url.hostname or "").rstrip(".").lower() != "github.com":
        return False
    parts = normpath(unquote(url.path).replace("\\", "/")).lower().strip("/").split("/")
    return parts[:2] == STORYBOOK_REPOSITORY.split("/") and parts[2:3] in (["blob"], ["tree"])


def platform_storybook_url(value: str) -> bool:
    url = urlsplit(value.replace("\\", "/"))
    if unquote(url.hostname or "").rstrip(".").lower() != "hjung3113.github.io":
        return False
    path = normpath(unquote(url.path).replace("\\", "/"))
    query = parse_qs(url.query)
    if path in {"/analytics-platform/storybook", "/analytics-platform/storybook/index.html"}:
        return any(re.fullmatch(r"/(?:docs|story)/[^/]+/?", item) for item in query.get("path", []))
    return path == "/analytics-platform/storybook/iframe.html" and bool(query.get("id"))


def diagram_git_ref(value: str) -> dict[str, str]:
    url = urlsplit(value)
    match = re.fullmatch(r"/([^/]+/[^/]+)/blob/([0-9a-f]{40})/(.+)", unquote(url.path))
    if url.scheme != "https" or url.netloc != "github.com" or match is None:
        raise ValueError("verified LikeC4 node links must be pinned GitHub blob URLs")
    repo, rev, path = match.groups()
    ref = {"kind": "git", "repo": repo, "rev": rev, "path": path}
    if url.fragment:
        ref["lines"] = unquote(url.fragment)
    return ref


def legend_badge(label: Path, tree: dict) -> dict | None:
    def is_swatch(node, status):
        return (node.get("name") == "EvidenceStatus" and not node.get("children")
                and node["attributes"] == [{"type": "mdxJsxAttribute", "name": "status", "value": status}])

    children = tree.get("children", [])
    statuses = ("verified", "inferred", "unknown", "blocked")
    # These two pages explain the badge vocabulary with a fixed list of swatches.
    legend_text = {
        Path("getting-started/index.mdx"): [("text", " 인용한 출처에서 확인했습니다.")],
        Path("platform-foundation/design-system/tokens.mdx"): [
            ("text", " "), ("inlineCode", "verified"), ("text", " — 출처에서 확인한 항목"),
        ],
    }
    if label in legend_text:
        for node in children:
            items = node.get("children", [])
            if node["type"] != "list" or len(items) != len(statuses):
                continue
            paragraphs = [item.get("children", []) for item in items]
            if not all(len(entries) == 1 and entries[0]["type"] == "paragraph" for entries in paragraphs):
                continue
            rows = [entries[0].get("children", []) for entries in paragraphs]
            if all(row and is_swatch(row[0], status) for row, status in zip(rows, statuses)):
                if [(entry["type"], entry.get("value")) for entry in rows[0][1:]] == legend_text[label]:
                    return rows[0][0]
        return None
    if label != Path("getting-started/map.mdx"):
        return None
    lines = {}
    for node in children:
        lines.setdefault(node.get("line"), []).append(node)
    for entries in lines.values():
        if len(entries) == len(statuses) and all(
            node["type"] == "mdxJsxFlowElement" and is_swatch(node, status)
            for node, status in zip(entries, statuses)
        ):
            return entries[0]
    return None


def export_diagram_model(directory: Path, model: str) -> dict:
    cli = ROOT / "apps/docs/node_modules/.bin/likec4"
    with tempfile.TemporaryDirectory() as scratch:
        output = Path(scratch) / "model.json"
        result = subprocess.run(
            [str(cli), "export", "json", "--skip-layout", str(directory), "-o", str(output)],
            capture_output=True, encoding="utf-8", check=False,
        )
        if result.returncode:
            raise ValueError(f"LikeC4 model export failed: {model}")
        return read_json(output)


def diagram_nodes(data: dict, model: str, view_id: str):
    if view_id not in data["views"]:
        raise ValueError(f"unknown LikeC4 view: {model}/{view_id}")
    for node in data["views"][view_id]["nodes"]:
        model_ref = node.get("modelRef")
        element = data["elements"].get(model_ref, {})
        verified = any(entry.get("metadata", {}).get("evidenceStatus") == "verified" for entry in (node, element))
        links = dict.fromkeys(link["url"] for entry in (element, node) for link in entry.get("links") or ())
        yield node["id"], model_ref, links, verified


def verified_diagram_nodes(data: dict, model: str, view_id: str):
    for node_id, model_ref, links, verified in diagram_nodes(data, model, view_id):
        if verified:
            yield node_id, model_ref, links


class SourceResolver:
    def __init__(self, root: Path):
        self.atlas = root / "atlas"
        self.models = self.atlas / "models"
        self.repositories = {
            repository_key(repo) for repo in read_json(root / "automation/policy/sources.json")["repositories"]
        }
        self.snapshots = {}
        self.bundles = {}
        self.component_props = None
        self.diagram_models = {}

    def diagram_model(self, model: str):
        if model not in {"sample", "platform"}:
            raise ValueError(f"unknown LikeC4 model: {model}")
        if model not in self.diagram_models:
            self.diagram_models[model] = export_diagram_model(self.models / model, model)
        return self.diagram_models[model]

    def verified_view_nodes(self, model: str, view_id: str):
        for node_id, _, links in verified_diagram_nodes(self.diagram_model(model), model, view_id):
            yield node_id, links

    def load_bundle(self, name: str, page: dict) -> list[dict]:
        if name not in self.bundles:
            path = self.atlas / "bundles" / f"{name}.json"
            if symlinked_path(path, self.atlas.parent):
                raise ValueError(f"feature bundle must be a regular file: {name}")
            try:
                self.bundles[name] = read_json(path)
            except FileNotFoundError as exc:
                raise ValueError(f"missing feature bundle: {name}") from exc
        bundle = self.bundles[name]
        if page.get("source_revision") != bundle["revision"]:
            raise ValueError(f"page source_revision differs from feature bundle revision: {name}")
        repo = page.get("source_repository")
        if not isinstance(repo, str) or repository_key(repo) != repository_key(bundle["repository"]):
            raise ValueError(f"page source_repository differs from feature bundle repository: {name}")
        return bundle["sources"]

    def check(
        self, attrs: dict, page: dict, sources: list[dict] | None, *, historical: bool = False,
    ) -> None:
        kind = attrs.get("kind")
        if kind == "document":
            if sources is not None:
                if platform_file_url(attrs.get("url", "")):
                    raise ValueError("a platform blob or tree URL requires a git SourceRef")
                if attrs.get("status") == "verified":
                    raise ValueError("a document SourceRef cannot be verified")
            if historical and not re.fullmatch(r"https://github\.com/[^\s\\\x00-\x1f\x7f]+", attrs.get("url", "")):
                raise ValueError("invalid SourceRef document URL")
            return
        if kind not in {"git", "storybook"}:
            raise ValueError("unknown SourceRef kind")
        repo = repository_key(attrs.get("repo", "")) if kind == "git" else STORYBOOK_REPOSITORY
        if repo not in self.repositories:
            raise ValueError(f"SourceRef repository is not allowlisted: {repo}")
        rev = attrs.get("rev", "")
        if re.fullmatch(r"[0-9a-fA-F]{40}", rev) is None:
            raise ValueError("invalid SourceRef revision")
        batch = attrs.get("batchRev", rev) if kind == "storybook" else rev
        if "batchRev" in attrs and (kind != "storybook" or batch.lower() == rev.lower()
                                    or re.fullmatch(r"[0-9a-fA-F]{40}", batch) is None):
            raise ValueError("invalid Storybook batch revision")
        if page.get("source_revision") is not None and page["source_revision"] != batch:
            raise ValueError("SourceRef revision differs from page source_revision")
        end = None
        if kind == "git":
            path = attrs.get("path", "")
            if re.search(r"[\x00-\x1f\x7f]", path) or any(part in {"", ".", ".."} for part in path.split("/")):
                raise ValueError("invalid SourceRef git path")
            if "lines" in attrs:
                match = SOURCE_LINES.fullmatch(attrs["lines"])
                if match is None or int(match[1]) > int(match[2] or match[1]):
                    raise ValueError("invalid SourceRef line range")
                end = int(match[2] or match[1])
        else:
            story_id = attrs.get("storyId", "")
            if re.fullmatch(r"[^\s/?#\\\x00-\x1f\x7f]+", story_id) is None:
                raise ValueError("invalid SourceRef Story ID")
        if historical and sources is None:
            return
        snapshot = self.snapshot(repo, kind)
        if kind == "storybook" and snapshot.observed_revision != rev:
            raise ValueError("Storybook SourceRef does not match the snapshot's observed revision")
        if repository_key(snapshot.repository) != repo or snapshot.revision != batch:
            raise ValueError("SourceRef revision or repository does not match the snapshot")
        if kind == "git":
            entry = snapshot.entries.get((path,))
            if entry is None or entry.get("is_symlink"):
                raise ValueError(f"SourceRef git path is not a regular blob in the snapshot: {path}")
            if end is not None and end > (entry.get("line_count") or 0):
                raise ValueError("SourceRef line range is outside the git blob")
        else:
            if (story_id,) not in snapshot.entries:
                raise ValueError(f"SourceRef Story ID is missing from the snapshot: {story_id}")

        if sources is None:
            return
        matches = (
            item for item in sources if repository_key(item["repository"]) == repo and item["revision"] == batch
        )
        if kind == "git":
            key = git_ref_key(attrs)
            for item in matches:
                source = item if item["kind"] == "git" else defining_git(item)
                if source is not None and git_ref_key(git_fields(source)) == key:
                    return
            location = f"{path}#{attrs['lines']}" if "lines" in attrs else f"{path} (whole file)"
            raise ValueError(f"SourceRef exact Git source is missing from the feature bundle: {location}")
        elif not any(
            item["kind"] == kind and item["story_id"] == story_id and item.get("observed_revision", batch) == rev
            for item in matches
        ):
            raise ValueError(f"SourceRef Story ID is missing from the feature bundle: {story_id}")

    def snapshot(self, repo: str, kind: str):
        key = (repo, kind)
        if key not in self.snapshots:
            self.snapshots[key] = read_snapshot(self.atlas / "snapshots" / repo.split("/")[1], kind)
        return self.snapshots[key]

    def component_refs(self, component: str):
        if self.component_props is None:
            self.component_props = read_json(
                self.atlas / "snapshots" / STORYBOOK_REPOSITORY.split("/")[1] / "component-props.json"
            )
        data = self.component_props
        meta = next((entry for entry in data["components"] if entry["name"] == component), None)
        if meta is None:
            raise ValueError(f"PropsTable component is missing from the snapshot: {component}")
        base = {
            "kind": "git", "repo": data["snapshot"]["repository"],
            "rev": data["snapshot"]["revision"], "path": meta["source_path"],
        }
        yield dict(base, lines=f"L{meta['export_line']}")
        # Use the same variant line and fallback as the PropsTable renderer.
        variant_lines = {entry["label"]: entry["line"] for entry in meta.get("variants", [])}
        for prop in data["props"]:
            if prop["component"] != component:
                continue
            for variant in prop.get("variants", []):
                line = variant.get("line")
                if line is None:
                    line = variant_lines.get(variant["label"])
                yield dict(base, lines=f"L{line}") if line is not None else base
            yield {
                "kind": "component_prop", "component": component, "prop": prop["prop"],
                "repo": base["repo"], "rev": base["rev"],
            }

    def story_refs(self, title: str):
        snapshot = self.snapshot(STORYBOOK_REPOSITORY, "storybook")
        matches = [entry for entry in snapshot.entries.values()
                   if entry["title"] == title and entry["type"] in {"docs", "story"}]
        if not matches:
            raise ValueError(f"StoryList title is missing from the snapshot: {title}")
        revisions = {"rev": snapshot.observed_revision}
        if snapshot.revision != snapshot.observed_revision:
            revisions["batchRev"] = snapshot.revision
        for entry in matches:
            yield {"kind": "storybook", "storyId": entry["id"], **revisions}

    def check_rendered_ref(self, attrs: dict, page: dict, sources: list[dict]) -> None:
        if attrs["kind"] != "component_prop":
            self.check(attrs, page, sources)
        elif not any(
            item["kind"] == "component_prop" and repository_key(item["repository"]) == repository_key(attrs["repo"])
            and item["revision"] == attrs["rev"] and item["component"] == attrs["component"]
            and item["prop"] == attrs["prop"] for item in sources
        ):
            raise ValueError(f"prop is missing from the feature bundle: {attrs['component']}.{attrs['prop']}")

    def validate_page(self, parsed: dict, label: Path) -> list[str]:
        if "error" in parsed:
            raise ValueError(f"MDX evidence parse error: {parsed['error']}")
        page, tree = parsed["data"], parsed["tree"]
        if not isinstance(page, dict):
            raise ValueError("expected a frontmatter mapping")
        name = feature_bundle_name(label, page)
        sources = self.load_bundle(name, page) if name is not None else None
        historical = label.is_relative_to(SYNC_LOG)
        historical_unbound = historical and sources is None
        needs_bundle = not historical_unbound and page.get("status") == "verified"
        issues = []
        definitions = {}
        for node in mdx_nodes(tree):
            if node["type"] == "definition":
                definitions.setdefault(node["identifier"], node["url"])

        badges, supported, evidence_links = [], set(), []
        swatch = legend_badge(label, tree)

        def issue(node, message):
            issues.append(f"{label}:{node.get('line', '?')}: {message}")

        def visit(node, claim=None, block=None, citation_visible=True):
            nonlocal needs_bundle
            kind, tag = node["type"], node.get("name")
            if citation_visible and kind in JSX_NODES:
                citation_visible = tag not in TAB_TAGS and not any(
                    (attribute.get("name") or "").lower() in HIDDEN_ATTRIBUTES
                    for attribute in node.get("attributes", [])
                )
            if starts_claim(node):
                claim = id(node)
            if kind == "paragraph" or tag == "summary":
                block = id(node)
                if claim is None and kind == "paragraph" and any(
                    child.get("name") == "TraceLayer" for child in node.get("children", [])
                ):
                    claim = block

            link = node.get("url") if kind == "link" else None
            if kind == "linkReference":
                link = definitions.get(node["identifier"])
            if kind in JSX_NODES and tag == "Revision":
                issue(node, "authored Revision is forbidden. Page provenance is rendered from frontmatter")
                return
            if node.get("leaf") and node.get("children"):
                issue(node, f"{tag} cannot have children")

            if kind in JSX_NODES and tag in {"SourceRef", "PropsTable", "StoryList", "EvidenceStatus",
                                             "LikeC4", "a", "Card"}:
                try:
                    attrs = literal_attributes(node, case_insensitive=tag in {"a", "Card"})
                    if tag in {"a", "Card"}:
                        link = attrs.get("href")
                    elif tag == "EvidenceStatus" and attrs.get("status") == "verified":
                        needs_bundle |= not historical_unbound
                        if (sources is not None or historical_unbound) and node is not swatch:
                            badges.append((node, claim, block))
                    elif tag == "SourceRef":
                        ref_kind = attrs.get("kind")
                        typed = ref_kind in {"git", "storybook"}
                        evidence = typed or attrs.get("status") == "verified"
                        if ref_kind == "document":
                            link = attrs.get("url")
                            evidence |= bool(link and platform_file_url(link))
                        needs_bundle |= evidence and not historical_unbound
                        if sources is not None or historical_unbound or not evidence:
                            self.check(attrs, page, sources, historical=historical)
                            if citation_visible and claim is not None and typed:
                                supported.add(claim)
                    elif tag in {"PropsTable", "StoryList"}:
                        needs_bundle = True
                        if sources is not None:
                            refs = (self.component_refs(attrs["component"]) if tag == "PropsTable"
                                    else self.story_refs(attrs["title"]))
                            for ref in refs:
                                self.check_rendered_ref(ref, page, sources)
                    elif tag == "LikeC4":
                        for node_id, links in self.verified_view_nodes(attrs.get("model", "sample"), attrs["viewId"]):
                            needs_bundle = True
                            if sources is None:
                                continue
                            if not links:
                                issue(node, f"verified LikeC4 node {node_id} needs a pinned GitHub blob link")
                            for url in links:
                                try:
                                    self.check(diagram_git_ref(url), page, sources)
                                except (OSError, ValueError, KeyError, TypeError) as exc:
                                    issue(node, f"LikeC4 node {node_id}: {exc}")
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    issue(node, exc)
            if link and not historical_unbound:
                try:
                    if platform_file_url(link):
                        needs_bundle = True
                        evidence_links.append((node, claim, block, "a platform blob or tree URL", "git"))
                    elif platform_storybook_url(link):
                        evidence_links.append((node, claim, block, "a platform Storybook deep link", "storybook"))
                except ValueError as exc:
                    issue(node, exc)
            if not node.get("leaf"):
                for child in node.get("children", []):
                    visit(child, claim, block, citation_visible)

        visit(tree)
        if needs_bundle and sources is None:
            page_kind = "navigation page" if label in NAVIGATION_PAGES else "page"
            issues.append(f"{label}: a {page_kind} with evidence requires feature_bundle")
        verified_scopes = {claim if claim is not None else block for _, claim, block in badges}
        for node, claim, block, description, ref_kind in evidence_links:
            if (claim if claim is not None else block) in verified_scopes:
                issue(node, f"{description} beside a verified badge requires a {ref_kind} SourceRef")
        for node, claim, _ in badges:
            if claim not in supported:
                if historical_unbound:
                    issue(node, "verified badge requires a visible citation in the same claim")
                else:
                    issue(node, "verified badge requires bundle-checked evidence in the same claim")
        return issues


def validate(
    root: Path = MDX_ROOT, schema: Path = SCHEMA, anchor: Path | None = None,
    *, evidence_root: Path = ROOT,
) -> list[str]:
    if anchor is None:
        anchor = ROOT if root == MDX_ROOT else root.parent
    link = symlinked_path(root, anchor)
    if link is not None:
        return [f"docs root must be a real directory under {anchor}: {link}"]
    if not root.is_dir():
        return [f"missing docs root: {root}"]

    issues = []
    pages = {}
    try:
        resolver = SourceResolver(evidence_root)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"invalid source repository allowlist: {exc}"]
    for entry in sorted(root.rglob("*")):
        label = entry.relative_to(root)
        if is_hidden(label) or (entry.is_dir() and not entry.is_symlink()):
            continue
        if entry.is_symlink() or not entry.is_file():
            issues.append(f"{label}: unsupported content entry")
        elif entry.name == "meta.json":
            try:
                json.loads(entry.read_text(encoding="utf-8"), parse_constant=reject_json_constant)
            except (OSError, ValueError) as exc:
                issues.append(f"{label}: invalid navigation JSON: {exc}")
        elif entry.name.endswith(".mdx"):
            try:
                pages[label] = entry.read_text(encoding="utf-8")
            except (OSError, ValueError) as exc:
                issues.append(f"{label}: could not read page: {exc}")
        else:
            issues.append(f"{label}: unsupported content file")
    if pages:
        try:
            parsed_pages = extract_mdx(list(pages.values()))
        except (OSError, ValueError) as exc:
            issues.append(f"could not extract MDX evidence: {exc}")
        else:
            for label, parsed in zip(pages, parsed_pages, strict=True):
                try:
                    issues.extend(resolver.validate_page(parsed, label))
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    issues.append(f"{label}: could not read page evidence: {exc}")
    else:
        issues.append("no MDX pages found")

    try:
        proposal_schema = json.loads(schema.read_text(encoding="utf-8"))
        required = set(proposal_schema["required"])
        if not {"doc_id", "bundle_id", "sections", "source_revision", "review_required"}.issubset(required):
            issues.append("proposal schema missing mandatory gates")
    except (FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        issues.append(f"invalid schema: {exc}")

    return issues


if __name__ == "__main__":
    errors = validate() + validate_repo_links()
    if errors:
        print("Documentation checks FAILED:")
        for error in errors:
            print(f"- {error}")
        sys.exit(1)
    print("Documentation checks passed (offline content, links and source evidence).")
