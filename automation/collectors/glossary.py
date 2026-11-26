"""Deterministic generator for the Knowledge Hub glossary section from platform GLOSSARY.md."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

from automation.collectors.db_schema_docs import normalize_evidence
from automation.published import published_tree
from automation.verification import compare_claims, record_demotion, reviewed_status, set_page_fields

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DOCS_DIR = ROOT / "apps/docs/content/docs"
GLOSSARY_DIR = Path("getting-started/glossary")
DEFAULT_SPEC_PATH = ROOT / "atlas/specs/glossary.json"
GLOSSARY_BUNDLE = Path("atlas/bundles/glossary.json")
DEFAULT_REPOSITORY = "hjung3113/analytics-platform"
DEFAULT_REVISION = "5f443aeff4ab5bba800ba19374b51366f81b370d"
GLOSSARY_PATH = "GLOSSARY.md"
SYNC_LOG_DIR = Path("decisions-operations/sync-log")

WORD_CHAR = r"A-Za-z0-9_가-힣"
KOREAN_PARTICLES = (
    r"(?:은|는|이|가|을|를|의|도|"
    r"(?:에서|에|으로|로|부터|까지|에게|한테)(?:는|도|만|의)?|"
    r"(?:과|와)(?:는|도|만)?|만(?:은|이|을|의|도)?)"
)
GENERIC_NAMES = {"플랫폼"}


@dataclass(frozen=True)
class TopicSpec:
    slug: str
    title: str
    description: str
    sections: tuple[str, ...]


TOPIC_SPECS: tuple[TopicSpec, ...] = (
    TopicSpec(
        slug="screen-copy",
        title="화면 표기",
        description="화면 문구와 요청·상태 표기 용어",
        sections=("화면 표기",),
    ),
    TopicSpec(
        slug="access-scope",
        title="접근 범위와 권한",
        description="Site, Line, Scope 등 물리 조직과 접근 범위 용어",
        sections=("물리 조직과 접근 범위",),
    ),
    TopicSpec(
        slug="equipment-process",
        title="설비와 공정",
        description="설비 식별 계층, 공정 범위, 설비 내부 단위, 생산 실행과 제품 라우팅 용어",
        sections=(
            "설비 식별 계층",
            "공정 범위와 설비 그룹",
            "설비 내부 단위와 설정",
            "생산 실행",
            "제품 라우팅",
        ),
    ),
    TopicSpec(
        slug="platform-architecture",
        title="플랫폼 구성",
        description="플랫폼, 셸, SDK, 메뉴, 호스트 조립과 권한 선언 용어",
        sections=("플랫폼 구성",),
    ),
    TopicSpec(
        slug="analysis-layout",
        title="분석 조건과 화면 배치",
        description="분석 조건, 분석 보드, 메뉴 화면 배치, 조회·드릴과 설비 시각화 용어",
        sections=(
            "분석 조건과 분석 보드",
            "메뉴 화면 안 배치",
            "조회·드릴·데이터 신뢰",
            "설비 시각화(EV)",
        ),
    ),
    TopicSpec(
        slug="work-systems",
        title="업무 시스템과 협업",
        description="Managed System, 작업, 협업과 발행·검토 용어",
        sections=("업무 시스템과 협업",),
    ),
    TopicSpec(
        slug="feature-domain",
        title="기능 도메인",
        description="VOC, Task, Finding, Survey 등 기능 도메인 용어",
        sections=("기능 도메인",),
    ),
    TopicSpec(
        slug="log-dev",
        title="표준 로그 개발",
        description="로그 지식 허브 명세와 표준 로그 개발(후보 용어 포함) 용어",
        sections=("로그 지식 허브 명세", "표준 로그 개발 (log-dev)"),
    ),
    TopicSpec(
        slug="ambiguities",
        title="헷갈리기 쉬운 용어",
        description="혼용을 피하기 위해 정리한 모호성 해소 목록",
        sections=("Flagged Ambiguities",),
    ),
)

SECTION_TO_TOPIC: dict[str, TopicSpec] = {
    section: spec for spec in TOPIC_SPECS for section in spec.sections
}

_BLOCK_HEADER_RE = re.compile(r"^\*\*.+\*\*.*:$")
_BULLET_TERM_RE = re.compile(r"^- (\*\*.+?\*\*[^—:]*)(?:\s*—\s*|:\s*)(.+)$")
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_MD_INLINE_RE = re.compile(
    r"`[^`]*`|(?<!\\)\[((?:`[^`]*`|\\.|[^\[\]`\\])+)\]\("
)
_RESOLUTION_RE = re.compile(r"\s+(?=Resolved\b)")
_CODE_ANNOTATION_RE = re.compile(r"\s*\(((?:`[^`]*`|[^()`])*`[^`]+`(?:`[^`]*`|[^()`])*)\)")


@dataclass(frozen=True)
class GlossaryTerm:
    section: str
    subsection: str | None
    line: int
    header: str
    names: tuple[str, ...]
    codes: tuple[str, ...]
    definition: str
    avoid: str
    resolution: str = ""


@dataclass
class ParsedGlossary:
    terms_by_section: dict[str, list[GlossaryTerm]] = field(default_factory=dict)
    relationships_line: int | None = None
    example_dialogue_line: int | None = None

    @property
    def total_terms(self) -> int:
        return sum(len(items) for items in self.terms_by_section.values())


@dataclass(frozen=True)
class HubPage:
    rel_path: str
    url: str
    label: str
    search_text: str
    topic_text: str


def strip_markdown_links(text: str, *, keep_labels: bool = True) -> str:
    """Strip inline links with balanced destinations, leaving code spans intact."""
    parts: list[str] = []
    pos = 0
    for match in _MD_INLINE_RE.finditer(text):
        if match.start() < pos or match[1] is None:
            continue
        depth = 1
        end = match.end()
        while end < len(text) and depth:
            ch = text[end]
            end += 1
            if ch == "\\":
                end += 1
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
        if depth == 0:
            parts.extend((text[pos:match.start()], match[1] if keep_labels else " "))
            pos = end
    parts.append(text[pos:])
    return "".join(parts)


def extract_first_sentence(text: str) -> str:
    """Return the first sentence verbatim, preserving code spans and stripping links."""
    cleaned = re.sub(r"\s+", " ", strip_markdown_links(text.strip())).strip()
    if not cleaned:
        return ""
    in_code = False
    paren_depth = 0
    length = len(cleaned)
    for idx, ch in enumerate(cleaned):
        if ch == "`":
            in_code = not in_code
            continue
        if in_code:
            continue
        if ch == "(":
            paren_depth += 1
        elif ch == ")" and paren_depth > 0:
            paren_depth -= 1
        elif ch in ".!?" and paren_depth == 0:
            prefix = cleaned[max(0, idx - 4) : idx + 1].lower()
            if prefix.endswith(("e.g.", "i.e.", "etc.", "vs.")):
                continue
            prev_ch = cleaned[idx - 1] if idx > 0 else ""
            next_ch = cleaned[idx + 1] if idx + 1 < length else ""
            if prev_ch.isdigit() and next_ch.isdigit():
                continue
            if ch == "." and next_ch and next_ch not in ' \t\n"\'”’)]':
                continue
            end = idx + 1
            while end < length and cleaned[end] in '"\'”’)':
                end += 1
            if end == length or cleaned[end] == " ":
                return cleaned[:end].strip()
    return cleaned


def _extract_names_and_codes(header: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    names = tuple(m.strip() for m in re.findall(r"\*\*([^*]+)\*\*", header) if m.strip())
    codes = tuple(m.strip() for m in re.findall(r"`([^`]+)`", header) if m.strip())
    return names, codes


def _format_term_header(header: str) -> str:
    """Normalize a parsed term header, keeping bold names and backticked identifiers."""
    return strip_markdown_links(re.sub(r"\s+", " ", header).strip())


def _normalize_subsection_heading(subsection: str) -> str:
    if "Candidate" in subsection and "후보" not in subsection:
        return f"{subsection} (후보)"
    return subsection


def parse_glossary(text: str) -> ParsedGlossary:
    """Parse GLOSSARY.md into grouped GlossaryTerm entries and section anchors."""
    lines = text.splitlines()
    parsed = ParsedGlossary()
    top_section: str | None = None
    h3_section: str | None = None
    h4_section: str | None = None
    seen_sections: set[str] = set()

    i = 0
    total = len(lines)
    while i < total:
        line = lines[i]
        if line.startswith("## "):
            top_section = line[3:].strip()
            h3_section = None
            h4_section = None
            if top_section == "Relationships":
                parsed.relationships_line = i + 1
            elif top_section == "Example Dialogue":
                parsed.example_dialogue_line = i + 1
            elif top_section not in ("Language", "Flagged Ambiguities"):
                raise ValueError(f"Unmapped top-level section at line {i + 1}: {top_section!r}")
            i += 1
            continue

        if top_section == "Language":
            if line.startswith("### "):
                h3_section = line[4:].strip()
                h4_section = None
                if h3_section not in SECTION_TO_TOPIC:
                    raise ValueError(f"Unmapped Language ### section at line {i + 1}: {h3_section!r}")
                seen_sections.add(h3_section)
                parsed.terms_by_section.setdefault(h3_section, [])
                i += 1
                continue
            if line.startswith("#### "):
                h4_section = _normalize_subsection_heading(line[5:].strip())
                i += 1
                continue
            if h3_section is not None and _BLOCK_HEADER_RE.match(line.rstrip()):
                header_line = i + 1
                header = line.rstrip()[:-1].strip()
                i += 1
                para_lines: list[str] = []
                avoid_parts: list[str] = []
                got_para = False
                while i < total:
                    nxt = lines[i]
                    if (
                        nxt.startswith(("## ", "### ", "#### ", "- **"))
                        or _BLOCK_HEADER_RE.match(nxt.rstrip())
                    ):
                        break
                    if nxt.startswith("_Avoid_:"):
                        avoid_parts.append(nxt[len("_Avoid_:") :].strip())
                        i += 1
                        continue
                    if not nxt.strip():
                        if para_lines:
                            got_para = True
                        i += 1
                        continue
                    if not got_para:
                        para_lines.append(nxt.strip())
                    i += 1
                definition = extract_first_sentence(" ".join(para_lines))
                if not definition:
                    raise ValueError(f"Empty definition for term at line {header_line}: {header!r}")
                names, codes = _extract_names_and_codes(header)
                avoid = strip_markdown_links(" ".join(avoid_parts)).strip()
                parsed.terms_by_section[h3_section].append(
                    GlossaryTerm(
                        section=h3_section,
                        subsection=h4_section,
                        line=header_line,
                        header=_format_term_header(header),
                        names=names,
                        codes=codes,
                        definition=definition,
                        avoid=avoid,
                    )
                )
                continue
            if h3_section is not None and line.startswith("- **"):
                match = _BULLET_TERM_RE.match(line)
                if not match:
                    raise ValueError(f"Could not parse bullet term at line {i + 1}: {line!r}")
                header = match.group(1).strip()
                body = match.group(2).strip()
                avoid = ""
                avoid_match = re.search(r"\s+_Avoid_:\s*(.+)$", body)
                if avoid_match:
                    avoid = strip_markdown_links(avoid_match.group(1)).strip().rstrip(".")
                    body = body[: avoid_match.start()].strip()
                definition = extract_first_sentence(body)
                if not definition:
                    raise ValueError(f"Empty bullet definition at line {i + 1}: {line!r}")
                names, codes = _extract_names_and_codes(header)
                parsed.terms_by_section[h3_section].append(
                    GlossaryTerm(
                        section=h3_section,
                        subsection=h4_section,
                        line=i + 1,
                        header=_format_term_header(header),
                        names=names,
                        codes=codes,
                        definition=definition,
                        avoid=avoid,
                    )
                )
                i += 1
                continue

        elif top_section == "Flagged Ambiguities" and line.startswith("- "):
            seen_sections.add("Flagged Ambiguities")
            parsed.terms_by_section.setdefault("Flagged Ambiguities", [])
            body = line[2:].strip()
            definition_text, *resolution = _RESOLUTION_RE.split(body, maxsplit=1)
            prefix = re.split(r"\s+(?:was|can|were)\b", body, maxsplit=1)[0]
            quoted = [q.strip() for q in re.findall(r'"([^"]+)"', prefix) if q.strip()]
            if not quoted:
                raise ValueError(f"Could not extract ambiguity term at line {i + 1}: {line!r}")
            header = " · ".join(f"**{q}**" for q in quoted)
            parsed.terms_by_section["Flagged Ambiguities"].append(
                GlossaryTerm(
                    section="Flagged Ambiguities",
                    subsection=None,
                    line=i + 1,
                    header=header,
                    names=tuple(quoted),
                    codes=(),
                    definition=extract_first_sentence(definition_text),
                    avoid="",
                    resolution=strip_markdown_links(resolution[0]) if resolution else "",
                )
            )
            i += 1
            continue

        i += 1

    if not seen_sections:
        raise ValueError("No glossary sections parsed from input")
    return parsed


def _escape_mdx_outside_code(text: str) -> str:
    """Escape GFM table pipes and MDX-sensitive characters cleanly."""
    out: list[str] = []
    pos = 0
    for match in _INLINE_CODE_RE.finditer(text):
        seg = text[pos : match.start()]
        seg = _escape_plain_segment(seg)
        out.append(seg)
        code = match.group(0).replace("|", "\\|")
        out.append(code)
        pos = match.end()
    out.append(_escape_plain_segment(text[pos:]))
    return "".join(out)


def _escape_plain_segment(seg: str) -> str:
    seg = seg.replace("|", "\\|")
    seg = seg.replace("<", "&#60;").replace(">", "&#62;")
    seg = seg.replace("{", "&#123;").replace("}", "&#125;")
    return seg


def _extract_frontmatter_and_body(source: str) -> tuple[dict[str, str], str]:
    if not source.startswith("---\n"):
        return {}, source
    end = source.find("\n---\n", 4)
    if end == -1:
        return {}, source
    fm_block = source[4:end]
    body = source[end + 5 :]
    meta: dict[str, str] = {}
    for line in fm_block.splitlines():
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.+)$", line)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip("'\"")
    return meta, body


def _clean_mdx_for_matching(body: str, *, keep_link_labels: bool = True) -> str:
    # Strip JSX tags/attributes so file paths or SHA hashes inside SourceRef do not match.
    cleaned = re.sub(r"<[A-Za-z][^>]*/>", " ", body)
    cleaned = re.sub(r"</?[A-Za-z][^>]*>", " ", cleaned)
    return strip_markdown_links(cleaned, keep_labels=keep_link_labels)


def _page_url(rel_path: str) -> str:
    if rel_path == "index.mdx":
        return "/docs/"
    if rel_path.endswith("/index.mdx"):
        return "/docs/" + rel_path[: -len("index.mdx")]
    return "/docs/" + rel_path[: -len(".mdx")] + "/"


def load_hub_pages(docs_dir: Path, *, overlay_dir: Path | None = None) -> list[HubPage]:
    """Load Hub pages in path order, with projected files replacing current ones."""
    paths = {}
    for directory in (docs_dir, overlay_dir):
        if directory is not None:
            paths.update((p.relative_to(directory), p) for pattern in ("*.mdx", "meta.json")
                         for p in directory.rglob(pattern))
    meta_titles: dict[str, str] = {}
    for relative, meta_file in paths.items():
        if relative.name != "meta.json":
            continue
        rel_dir = relative.parent.as_posix()
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get("title"), str):
            meta_titles[rel_dir] = data["title"].strip()

    raw_pages: list[tuple[str, str, str, str]] = []
    title_counts: dict[str, int] = {}
    for relative, path in sorted(paths.items(), key=lambda item: item[0].as_posix()):
        if relative.suffix != ".mdx" or relative == GLOSSARY_DIR.with_suffix(".mdx") or relative.is_relative_to(GLOSSARY_DIR):
            continue
        meta, body = _extract_frontmatter_and_body(path.read_text(encoding="utf-8"))
        if relative.is_relative_to(SYNC_LOG_DIR):
            # Publish can append model output after deterministic sync has finished.
            body = body.partition("\n## 모델 초안\n")[0]
        title = meta.get("title") or path.stem
        description = meta.get("description", "")
        title_counts[title] = title_counts.get(title, 0) + 1
        raw_pages.append((relative.as_posix(), title, description, body))

    hub_pages: list[HubPage] = []
    for rel, title, description, body in raw_pages:
        label = title
        if title_counts.get(title, 0) > 1:
            parent_rel = Path(rel).parent.as_posix()
            folder_title = meta_titles.get(parent_rel)
            if folder_title and folder_title != title:
                label = f"{folder_title} › {title}"
            else:
                label = f"{parent_rel} › {title}"
        headings = re.findall(r"^ {0,3}#{1,6}[ \t]+(.+)$", body, flags=re.MULTILINE)
        hub_pages.append(
            HubPage(
                rel_path=rel,
                url=_page_url(rel),
                label=label,
                search_text="\n".join((title, description, _clean_mdx_for_matching(body))),
                topic_text=_clean_mdx_for_matching("\n".join((title, *headings)), keep_link_labels=False),
            )
        )
    return hub_pages


def _whole_word_pattern(token: str) -> re.Pattern[str]:
    escaped = re.escape(token)
    first = token[0]
    last = token[-1]
    left = rf"(?<![{WORD_CHAR}])" if re.match(rf"[{WORD_CHAR}]", first) else ""
    right = rf"{KOREAN_PARTICLES}?(?![{WORD_CHAR}])" if re.match(rf"[{WORD_CHAR}]", last) else ""
    return re.compile(left + escaped + right)


def match_hub_pages(term: GlossaryTerm, hub_pages: list[HubPage], limit: int = 5) -> list[HubPage]:
    """Return up to `limit` hub pages mentioning any term name or code identifier, by path order."""
    tokens = list(dict.fromkeys([*term.names, *term.codes]))
    if not tokens or not hub_pages:
        return []
    patterns = [(_whole_word_pattern(tok), tok in GENERIC_NAMES) for tok in tokens]
    matches: list[HubPage] = []
    for page in hub_pages:
        if any(pat.search(page.topic_text if generic else page.search_text) for pat, generic in patterns):
            matches.append(page)
            if len(matches) >= limit:
                break
    return matches


def _render_term_cell(header: str) -> str:
    if not _INLINE_CODE_RE.search(header):
        return _escape_mdx_outside_code(header)
    # Unwrap code annotations while retaining prose qualifiers and compound term names.
    header = _CODE_ANNOTATION_RE.sub(r" \1 ", header)
    parts = re.split(r"(`[^`]+`)", header)
    return "&#10;".join(
        _escape_mdx_outside_code(part.strip(" ,·+/"))
        for part in parts if part.strip(" ,·+/")
    )


def _render_table(terms: list[GlossaryTerm], blob_base: str, hub_pages: list[HubPage], *, ambiguities: bool) -> list[str]:
    lines = [
        f"| 용어 | 정의 | {'해결' if ambiguities else '피할 말'} | 원문 | 허브 페이지 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for term in terms:
        term_cell = _render_term_cell(term.header)
        def_cell = _escape_mdx_outside_code(term.definition)
        note_cell = _escape_mdx_outside_code(term.resolution if ambiguities else term.avoid)
        source_cell = f"[#L{term.line}]({blob_base}#L{term.line})"
        mentions = match_hub_pages(term, hub_pages)
        hub_cell = " ".join(f"[{_escape_mdx_outside_code(p.label)}]({p.url})" for p in mentions)
        lines.append(f"| {term_cell} | {def_cell} | {note_cell} | {source_cell} | {hub_cell} |")
    return lines


def _render_frontmatter(
    *,
    title: str,
    description: str,
    repository: str,
    revision: str,
    bundle_id: str,
    full: bool,
) -> list[str]:
    lines = [
        "---",
        f"title: {json.dumps(title, ensure_ascii=False)}",
        f"description: {json.dumps(description, ensure_ascii=False)}",
    ]
    if full:
        lines.append("full: true")
    lines.extend(
        [
            "status: draft",
            f"feature_bundle: {bundle_id}",
            f"source_repository: {repository}",
            f"source_revision: {revision}",
            "---",
        ]
    )
    return lines


def render_glossary_files(
    parsed: ParsedGlossary,
    *,
    repository: str,
    revision: str,
    bundle_id: str = "glossary",
    hub_pages: list[HubPage] | None = None,
    source_path: str = GLOSSARY_PATH,
) -> dict[str, str]:
    """Render `meta.json`, `index.mdx`, and all topic `.mdx` files deterministically."""
    pages_hub = hub_pages or []
    blob_base = f"https://github.com/{repository}/blob/{revision}/{source_path}"
    files: dict[str, str] = {}

    meta = {
        "title": "용어집",
        "pages": [spec.slug for spec in TOPIC_SPECS],
    }
    files["meta.json"] = json.dumps(meta, indent=2, ensure_ascii=False) + "\n"

    index_lines = _render_frontmatter(
        title="용어집",
        description="플랫폼 GLOSSARY.md 기반 도메인 용어와 정의",
        repository=repository,
        revision=revision,
        bundle_id=bundle_id,
        full=False,
    )
    index_lines.extend(
        [
            "",
            "플랫폼 저장소 [`GLOSSARY.md`]({blob})에 정의된 도메인 용어를 주제별로 묶은 참고 색인입니다. (총 {total}개 항목)".format(
                blob=blob_base, total=parsed.total_terms
            ),
            "",
            "| 주제 | 포함된 원문 절 | 항목 수 |",
            "| --- | --- | --- |",
        ]
    )
    for spec in TOPIC_SPECS:
        count = sum(len(parsed.terms_by_section.get(sec, ())) for sec in spec.sections)
        section_labels = ", ".join(spec.sections)
        index_lines.append(
            f"| [{spec.title}](/docs/getting-started/glossary/{spec.slug}/) | {section_labels} | {count} |"
        )

    other_links: list[str] = []
    if parsed.relationships_line is not None:
        other_links.append(f"[Relationships 원문]({blob_base}#L{parsed.relationships_line})")
    if parsed.example_dialogue_line is not None:
        other_links.append(f"[Example Dialogue 원문]({blob_base}#L{parsed.example_dialogue_line})")
    if other_links:
        index_lines.extend(["", "관계 정리와 대화 예시는 원문에서 확인합니다: " + " · ".join(other_links) + "."])

    files["index.mdx"] = "\n".join(index_lines) + "\n"

    for spec in TOPIC_SPECS:
        lines = _render_frontmatter(
            title=spec.title,
            description=spec.description,
            repository=repository,
            revision=revision,
            bundle_id=bundle_id,
            full=True,
        )
        for sec in spec.sections:
            terms = parsed.terms_by_section.get(sec, [])
            heading = "헷갈리기 쉬운 용어 (Flagged Ambiguities)" if sec == "Flagged Ambiguities" else sec
            if spec.sections != (spec.title,):
                lines.extend(["", f"## {heading}"])
            direct_terms: list[GlossaryTerm] = []
            subsection_order: list[str] = []
            by_subsection: dict[str, list[GlossaryTerm]] = {}
            for term in terms:
                if term.subsection is None:
                    direct_terms.append(term)
                else:
                    if term.subsection not in by_subsection:
                        subsection_order.append(term.subsection)
                        by_subsection[term.subsection] = []
                    by_subsection[term.subsection].append(term)
            if direct_terms:
                lines.append("")
                lines.extend(_render_table(direct_terms, blob_base, pages_hub, ambiguities=sec == "Flagged Ambiguities"))
            for sub in subsection_order:
                lines.extend(["", f"### {sub}", ""])
                lines.extend(_render_table(by_subsection[sub], blob_base, pages_hub, ambiguities=False))
        files[f"{spec.slug}.mdx"] = "\n".join(lines) + "\n"

    return files


def read_glossary_from_git(repo_dir: Path, revision: str, path: str = GLOSSARY_PATH) -> str:
    """Read GLOSSARY.md directly from a pinned git commit without touching the working tree."""
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), "show", f"{revision}:{path}"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git show {revision}:{path} failed: {err}")
    return proc.stdout.decode("utf-8")


def default_revision_from_spec(spec_path: Path = DEFAULT_SPEC_PATH) -> tuple[str, str, str]:
    if spec_path.is_file():
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        return (
            data.get("repository", DEFAULT_REPOSITORY),
            data.get("revision", DEFAULT_REVISION),
            data.get("bundle_id", "glossary"),
        )
    return DEFAULT_REPOSITORY, DEFAULT_REVISION, "glossary"


def glossary_claim(text, bundle, read_blob):
    matter, _, body = text[4:].partition("\n---\n")
    fields = yaml.load(matter, Loader=yaml.BaseLoader)
    # Generated Hub navigation and line labels do not change the verified prose.
    body = re.sub(r"(?m)^(\| .*\[#L\d+\]\(https://github\.com/[^\n]+?\) \|)[^\n]*\|$", r"\1", body)
    body = re.sub(r"\[#L\d+\]\(https://github\.com/", "[source](https://github.com/", body)
    citations = []
    normalized = normalize_evidence(body, bundle, read_blob, citations=citations)
    prose = {key: value for key, value in fields.items() if key not in {"status", "verified_at", "source_revision"}}
    return (prose, normalized), citations


def glossary_statuses(published, files, bundle, read_blob, *, demotions=None):
    prior_path = published / GLOSSARY_BUNDLE
    prior_bundle = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.is_file() else None
    statuses = {}
    for name, candidate in files.items():
        if not name.endswith(".mdx"):
            continue
        relative = DEFAULT_DOCS_DIR.relative_to(ROOT) / GLOSSARY_DIR / name
        path = published / relative
        statuses[name] = ("draft", None)
        if not path.is_file():
            continue
        prior = path.read_text(encoding="utf-8")
        fields = yaml.load(prior[4:].partition("\n---\n")[0], Loader=yaml.BaseLoader)
        status = reviewed_status(fields, prior_bundle, bundle["bundle_id"])
        if status:
            old_claim, old_citations = glossary_claim(prior, prior_bundle, read_blob)
            new_claim, new_citations = glossary_claim(candidate, bundle, read_blob)
            changes = compare_claims(old_claim, new_claim, old_citations, new_citations)
            if not changes:
                statuses[name] = status
        else:
            changes = {"invalid prior status record": []} if fields.get("status") in {"reviewed", "verified"} else {}
        record_demotion(demotions, relative, changes)
    return statuses


def apply_glossary_statuses(files, statuses):
    for name, (status, verified_at) in statuses.items():
        files[name] = set_page_fields(files[name], {"status": status, "verified_at": verified_at})


def write_or_check(files: dict[str, str], out_dir: Path, *, check: bool, label: str = "glossary", preflight: bool = False) -> list[str]:
    """Check the output directory before writing, or report drift in check mode."""
    if out_dir.is_symlink() or (out_dir.exists() and not out_dir.is_dir()):
        return [f"invalid {label} output directory: {out_dir}"]
    if not out_dir.is_dir():
        if preflight:
            return []
        if check:
            return [f"missing {label} output directory: {out_dir}"]
        out_dir.mkdir(parents=True, exist_ok=True)
    existing = {p.name: p for p in out_dir.iterdir()}
    issues = [f"unexpected file in {label} output: {name}" for name in sorted(existing.keys() - files.keys())]
    invalid = {name for name in files.keys() & existing.keys()
               if existing[name].is_symlink() or not existing[name].is_file()}
    issues.extend(f"invalid generated file: {name}" for name in sorted(invalid))
    if preflight:
        return issues
    if not check:
        if not issues:
            for name, content in sorted(files.items()):
                (out_dir / name).write_text(content, encoding="utf-8")
        return issues
    for rel, expected in sorted(files.items()):
        if rel in invalid:
            continue
        if rel not in existing:
            issues.append(f"missing generated file: {rel}")
            continue
        actual = existing[rel].read_text(encoding="utf-8")
        if actual != expected:
            issues.append(f"{label} drift in {rel}")
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", type=Path, required=True, help="Local analytics-platform clone")
    parser.add_argument("--hub-root", type=Path, default=ROOT)
    parser.add_argument("--repository")
    parser.add_argument("--revision")
    parser.add_argument("--bundle-id")
    parser.add_argument("--docs-dir", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--directory-baseline", action="store_true",
                        help="Use a trusted fixture directory when Hub Git metadata is absent")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    default_repo, default_rev, default_bundle = default_revision_from_spec(
        args.hub_root / DEFAULT_SPEC_PATH.relative_to(ROOT))
    repository = args.repository or default_repo
    revision = args.revision or default_rev
    bundle_id = args.bundle_id or default_bundle
    hub_docs = args.hub_root / DEFAULT_DOCS_DIR.relative_to(ROOT)
    docs_dir = args.docs_dir or hub_docs
    out_dir = args.out_dir or hub_docs / GLOSSARY_DIR

    try:
        @cache
        def read_blob(pin, path):
            return read_glossary_from_git(args.repo_dir, pin, path).encode("utf-8")

        raw_glossary = read_blob(revision, GLOSSARY_PATH).decode("utf-8")
        parsed = parse_glossary(raw_glossary)
        files = render_glossary_files(
            parsed,
            repository=repository,
            revision=revision,
            bundle_id=bundle_id,
            hub_pages=load_hub_pages(docs_dir),
        )
        with published_tree(args.hub_root, allow_directory=args.directory_baseline) as (published, _):
            statuses = glossary_statuses(published, files, dict(repository=repository, revision=revision,
                                                                bundle_id=bundle_id), read_blob)
        apply_glossary_statuses(files, statuses)
        issues = write_or_check(files, out_dir, check=args.check)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
        print(f"glossary generation failed: {exc}", file=sys.stderr)
        return 1

    if issues:
        for issue in issues:
            print(f"- {issue}", file=sys.stderr)
        return 1
    action = "verified" if args.check else "wrote"
    print(f"Glossary {action} ({parsed.total_terms} terms across {len(TOPIC_SPECS)} pages) at {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
