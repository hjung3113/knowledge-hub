#!/usr/bin/env python3
"""Offline P0 checks for MDX sources and relative repository links (stdlib only)."""
from __future__ import annotations

import html
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
MDX_ROOT = ROOT / "apps/docs/content/docs"
SCHEMA = ROOT / "apps/agent/contracts/doc_proposal.schema.json"
ALLOWLIST = ROOT / "apps/docs/mdx-allowlist.json"

FIELD = re.compile(r"^([A-Za-z_][\w-]*) *: *(.*)$")
FRONTMATTER = re.compile(r"\A---\n(?P<header>.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)
STATUSES = {"draft", "sample", "reviewed", "verified"}
SHA = re.compile(r"[a-fA-F0-9]{40}")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})([^\n]*)$")
BLOCK_QUOTES = re.compile(r"^(?: {0,3}>[ \t]?)*")
LIST_MARKER = re.compile(r"^([ ]*)(?:[-+*]|[0-9]{1,9}[.)])[ \t]{1,4}(?=\S)")
INLINE_CODE = re.compile(r"(?<!`)`+(?!`)")
SPAN_BOUNDARY = re.compile(
    r"\n[ \t]*(?:\n|#{1,6}(?:\s|$)|[<>{]|(?:import|export)(?:\s|[{'\x22*])"
    r"|(?:[-+*]|[0-9]{1,9}[.)])[ \t]|(?:=+|-+|(?:_[ \t]*){3,})[ \t]*(?:\n|$))"
)
TAG_NAME = r"(?:[^\W\d]|\$)[\w$.:-]*"
TAG = re.compile(r"<(/?)(" + TAG_NAME + r")")
ATTRIBUTE = re.compile(r"""\s+([A-Za-z_][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
TAG_END = re.compile(r"\s*(?:/?>)")
ESM = re.compile(r"(?m)^\s*(?:import|export)(?=\s|[{'\x22*])")
UNSAFE = re.compile(r"<\s*script\b|javascript\s*:", re.IGNORECASE)
URL_WHITESPACE = str.maketrans("", "", "\t\r\n")
YAML_NON_STRING = re.compile(
    r"(?i:true|false|[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?"
    r"|0x[0-9a-f]+|0o[0-7]+|[+-]?\.inf|\.nan)"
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


def parse_scalar(value: str) -> str | None:
    """Read the single-line YAML scalars used by the portal contract."""
    value = value.strip()
    if value.startswith('"'):
        scalar, end = json.JSONDecoder().raw_decode(value)
        tail = value[end:]
    elif value.startswith("'"):
        match = re.match(r"'((?:[^']|'')*)'", value)
        if match is None:
            raise ValueError("invalid single-quoted scalar")
        scalar, tail = match[1].replace("''", "'"), value[match.end():]
    else:
        scalar = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
        if not scalar or scalar.startswith("#") or scalar.lower() in {"~", "null"}:
            return None
        if scalar[0] in "[{&*!>|" or ": " in scalar:
            raise ValueError("expected a single-line YAML scalar")
        return scalar
    if tail.strip() and not re.fullmatch(r"\s+#.*", tail):
        raise ValueError("unexpected content after quoted scalar")
    return scalar


def validate_frontmatter(text: str) -> list[str]:
    if not text.startswith("---\n"):
        return ["missing opening YAML frontmatter"]
    match = FRONTMATTER.match(text)
    if match is None:
        return ["missing closing YAML frontmatter"]

    fields = {}
    issues = []
    for line in match["header"].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        field = FIELD.fullmatch(line)
        if field is None:
            issues.append("frontmatter must use single-line YAML fields")
            continue
        key, value = field.groups()
        if key in fields:
            issues.append(f"duplicate frontmatter field: {key}")
            continue
        try:
            fields[key] = parse_scalar(value)
            if key in {"title", "description", "source_repository", "source_revision"} and fields[key] is not None:
                if not value.lstrip().startswith(('"', "'")) and YAML_NON_STRING.fullmatch(fields[key]):
                    issues.append(f"frontmatter {key} must be a string")
        except ValueError:
            fields[key] = None
            issues.append(f"invalid frontmatter scalar: {key}")

    if not (fields.get("title") or "").strip():
        issues.append("missing nonempty title in frontmatter")
    status = fields.get("status")
    if status is None:
        issues.append("missing status in frontmatter")
    elif status not in STATUSES:
        issues.append("invalid frontmatter status")
    if status == "verified":
        for key in ("source_repository", "source_revision", "verified_at"):
            if key not in fields:
                issues.append(f"verified status requires {key}")
    if "description" in fields and fields["description"] is None:
        issues.append("frontmatter description must be a string")
    if "source_repository" in fields and not (fields["source_repository"] or "").strip():
        issues.append("frontmatter source_repository must be a nonempty string")
    if "source_revision" in fields and not SHA.fullmatch(fields["source_revision"] or ""):
        issues.append("frontmatter source_revision must be a 40-hex SHA")
    if "verified_at" in fields:
        if status in {"draft", "sample"}:
            issues.append(f"{status} status forbids verified_at")
        value = fields["verified_at"] or ""
        try:
            if not ISO_DATE.fullmatch(value):
                raise ValueError
            date.fromisoformat(value)
        except ValueError:
            issues.append("frontmatter verified_at must be an ISO date")
    return issues


def strip_fences(text: str) -> str:
    lines = []
    opener = ""
    quote_depth = list_indent = 0
    fence_container = (0, 0)
    for line in text.splitlines():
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


def validate_tag(text: str, tag: re.Match, allowed: set[str]) -> tuple[int, str | None]:
    closing, name = tag.groups()
    issue = None if name in allowed else f"MDX tag {name} is not allowlisted"
    position = tag.end()
    while not closing and (attribute := ATTRIBUTE.match(text, position)):
        key = attribute[1].lower()
        value = attribute[2] if attribute[2] is not None else attribute[3]
        if key.startswith("on"):
            issue = issue or f"MDX event handler attribute {attribute[1]} is forbidden"
        if unsafe_content(value):
            issue = issue or "unsafe/incompatible raw MDX content"
        position = attribute.end()
    end = TAG_END.match(text, position)
    if end is None or (closing and end[0].endswith("/>")):
        return position, issue or f"MDX tag {name} requires plain string literal attributes"
    return end.end(), issue


def unsafe_content(text: str) -> bool:
    # URL parsing ignores ASCII tabs and newlines in a protocol name.
    decoded = html.unescape(text).translate(URL_WHITESPACE)
    return bool(UNSAFE.search(decoded))


def validate_mdx(text: str, allowed: set[str]) -> list[str]:
    """Scan MDX tokens in order so a backtick in a JSX attribute cannot hide it."""
    issues = []
    prose = []
    offset = start = 0
    for_token = re.compile(r"(?<!`)`+(?!`)|[<{}]")
    while token := for_token.search(text, offset):
        offset = token.end()
        if escaped(text, token.start()):
            continue
        char = token[0][0]
        if char == "`":
            closer = code_span_end(text, token)
            if closer:
                prose.append(text[start:token.start()])
                prose.append("\n" * text[token.start():closer.end()].count("\n"))
                offset = start = closer.end()
        elif char in "{}":
            issues.append("MDX expression braces are forbidden outside code")
        else:
            # Markdown autolinks are not JSX tags.
            if re.match(r"<(?:https?://|mailto:)[^\s<>]+>", text[token.start():]):
                continue
            tag = TAG.match(text, token.start())
            if tag:
                offset, issue = validate_tag(text, tag, allowed)
                if issue:
                    issues.append(issue)
            elif re.match(r"</?\s*>|<!", text[token.start():]):
                issues.append("MDX fragments, comments and declarations are forbidden")
            elif re.match(r"</?[^\s<]", text[token.start():]):
                issues.append("MDX tag syntax is not allowlisted")
    prose.append(text[start:])
    visible = "".join(prose)
    if ESM.search(visible) or unsafe_content(visible):
        issues.append("unsafe/incompatible raw MDX content")
    return list(dict.fromkeys(issues))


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


def target_exists(href: str, page: Path, root: Path = MDX_ROOT) -> bool:
    """Resolve local MDX navigation links."""
    cleaned = unquote(href.split("#", 1)[0].split("?", 1)[0])
    if not cleaned or re.match(r"^(?:[A-Za-z][A-Za-z0-9+.-]*:|//)", cleaned):
        return True

    if cleaned.startswith("/docs"):
        if cleaned != "/docs" and not cleaned.startswith("/docs/"):
            return False
        slug = cleaned.removeprefix("/docs").strip("/")
        base = root / slug
    elif cleaned.startswith("/"):
        # Non-doc application URLs are outside this offline checker.
        return True
    else:
        base = page.parent / cleaned

    candidates = [base, base.with_suffix(".mdx"), base / "index.mdx"]
    return any(candidate.is_file() and candidate.resolve().is_relative_to(root.resolve()) for candidate in candidates)


def validate_page(page: Path, root: Path = MDX_ROOT, allowed: set[str] | None = None) -> list[str]:
    text = page.read_text(encoding="utf-8")
    issues = validate_frontmatter(text)
    header = FRONTMATTER.match(text)
    body = strip_fences(text[header.end():] if header else text)
    if allowed is None:
        allowed = set(json.loads(ALLOWLIST.read_text(encoding="utf-8")))
    issues.extend(validate_mdx(body, allowed))
    for href in markdown_links(strip_inline_code(body)):
        if not target_exists(href, page, root):
            issues.append(f"missing local link target: {href}")
    return issues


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
    for line in strip_fences(text).splitlines():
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


def validate(root: Path = MDX_ROOT, schema: Path = SCHEMA) -> list[str]:
    if not root.is_dir():
        return [f"missing docs root: {root}"]

    issues = []
    try:
        names = json.loads(ALLOWLIST.read_text(encoding="utf-8"))
        if not isinstance(names, list) or not all(
            isinstance(name, str) and re.fullmatch(TAG_NAME, name)
            for name in names
        ) or len(set(names)) != len(names):
            raise ValueError("expected a list of distinct tag names")
        allowed = set(names)
    except (OSError, ValueError) as exc:
        return [f"invalid MDX allowlist: {exc}"]

    pages = sorted(root.rglob("*.mdx"))
    if not pages:
        issues.append("no MDX pages found")
    for page in pages:
        issues.extend(f"{page.relative_to(root)}: {issue}" for issue in validate_page(page, root, allowed))

    try:
        proposal_schema = json.loads(schema.read_text(encoding="utf-8"))
        required = set(proposal_schema["required"])
        if not {"doc_id", "bundle_id", "sections", "source_revision", "review_required"}.issubset(required):
            issues.append("proposal schema missing mandatory gates")
    except (FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        issues.append(f"invalid schema: {exc}")

    for meta in root.rglob("meta.json"):
        try:
            json.loads(meta.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(f"invalid navigation {meta}: {exc}")
    return issues


if __name__ == "__main__":
    errors = validate() + validate_repo_links()
    if errors:
        print("Documentation checks FAILED:")
        for error in errors:
            print(f"- {error}")
        sys.exit(1)
    print("Documentation checks passed (offline P0 gates only).")
