#!/usr/bin/env python3
"""Offline checks for the docs file set, proposal schema, links and evidence."""
from __future__ import annotations

import html
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml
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
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|$)", re.S)
SOURCE_TOKEN = re.compile(
    INLINE_CODE.pattern + r"""|<(?P<tag>[A-Za-z][\w.:-]*)(?=[\s/>])(?P<attrs>(?:"[^"]*"|'[^']*'|[^"'<>])*)>"""
)
SOURCE_ATTRIBUTE = re.compile(r"""\s+([A-Za-z][\w-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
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


def source_attributes(raw: str) -> dict[str, str]:
    attrs = {}
    offset = 0
    while match := SOURCE_ATTRIBUTE.match(raw, offset):
        name, double, single = match.groups()
        if name in attrs:
            raise ValueError(f"duplicate SourceRef attribute: {name}")
        attrs[name] = html.unescape(double if double is not None else single)
        offset = match.end()
    if raw[offset:].strip() not in {"", "/"}:
        raise ValueError("SourceRef requires quoted literal attributes")
    return attrs


def source_tags(text: str):
    offset = 0
    while token := SOURCE_TOKEN.search(text, offset):
        offset = token.end()
        if escaped(text, token.start()):
            continue
        if token["tag"] == "SourceRef":
            yield token
        elif token["tag"] is None and (closer := code_span_end(text, token)):
            offset = closer.end()


def feature_bundle_name(label: Path, page: dict) -> str | None:
    feature = label.parts[1] if len(label.parts) >= 3 and label.parts[0] == "features" else None
    name = page.get("feature_bundle", feature)
    if name is None and "feature_bundle" not in page:
        return None
    if not isinstance(name, str) or FEATURE_SLUG.fullmatch(name) is None:
        raise ValueError("feature_bundle must be a lowercase feature slug")
    if feature is not None and feature != name:
        raise ValueError(f"feature_bundle must match its feature directory: {feature}")
    return name


class SourceResolver:
    def __init__(self, root: Path):
        self.atlas = root / "atlas"
        self.repositories = {
            repository_key(repo) for repo in read_json(root / "automation/policy/sources.json")["repositories"]
        }
        self.snapshots = {}
        self.bundles = {}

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
        return bundle["sources"]

    def check(
        self, attrs: dict, page: dict, sources: list[dict] | None, *, historical: bool = False,
    ) -> None:
        kind = attrs.get("kind")
        if kind == "document":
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
        start = end = None
        if kind == "git":
            path = attrs.get("path", "")
            if re.search(r"[\x00-\x1f\x7f]", path) or any(part in {"", ".", ".."} for part in path.split("/")):
                raise ValueError("invalid SourceRef git path")
            if "lines" in attrs:
                match = SOURCE_LINES.fullmatch(attrs["lines"])
                if match is None or int(match[1]) > int(match[2] or match[1]):
                    raise ValueError("invalid SourceRef line range")
                start, end = int(match[1]), int(match[2] or match[1])
        else:
            story_id = attrs.get("storyId", "")
            if re.fullmatch(r"[^\s/?#\\\x00-\x1f\x7f]+", story_id) is None:
                raise ValueError("invalid SourceRef Story ID")
        if historical and sources is None:
            return
        cache_key = (repo, kind)
        if cache_key not in self.snapshots:
            self.snapshots[cache_key] = read_snapshot(self.atlas / "snapshots" / repo.split("/")[1], kind)
        snapshot = self.snapshots[cache_key]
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
            item for item in sources if item["kind"] == kind
            and repository_key(item["repository"]) == repo and item["revision"] == batch
        )
        if kind == "git":
            excerpts = [item for item in matches if item["path"] == path]
            if not excerpts:
                raise ValueError(f"SourceRef git path is missing from the feature bundle: {path}")
            if not any(
                "start_line" not in item
                or (start is not None and item["start_line"] <= start <= end
                    <= item.get("end_line", item["start_line"]))
                for item in excerpts
            ):
                raise ValueError(f"SourceRef line range is outside the feature bundle excerpts: {path}")
        elif not any(
            item["story_id"] == story_id and item.get("observed_revision", batch) == rev
            for item in matches
        ):
            raise ValueError(f"SourceRef Story ID is missing from the feature bundle: {story_id}")

    def validate_page(self, path: Path, label: Path) -> list[str]:
        text = path.read_text(encoding="utf-8")
        frontmatter = FRONTMATTER.match(text)
        page = yaml.safe_load(frontmatter[1]) if frontmatter else {}
        if not isinstance(page, dict):
            raise ValueError("expected a frontmatter mapping")
        body = text
        if frontmatter:
            body = "\n" * text[:frontmatter.end()].count("\n") + text[frontmatter.end():]
        body = strip_fences(body)
        name = feature_bundle_name(label, page)
        sources = self.load_bundle(name, page) if name is not None else None
        issues = []
        for tag in source_tags(body):
            try:
                self.check(source_attributes(tag["attrs"]), page, sources, historical=label.is_relative_to(SYNC_LOG))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                issues.append(f"{label}:{body.count(chr(10), 0, tag.start()) + 1}: {exc}")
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
    page_count = 0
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
            page_count += 1
            try:
                issues.extend(resolver.validate_page(entry, label))
            except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
                issues.append(f"{label}: could not read page evidence: {exc}")
        else:
            issues.append(f"{label}: unsupported content file")
    if not page_count:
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
