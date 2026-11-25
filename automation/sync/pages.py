"""Byte-preserving patches to curated MDX and deterministic sync-log pages."""

import hashlib
import html
import re
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from automation.collectors.bundle import vc
from automation.render import attribute, defining_git, escape_text, git_fields, render_proposal, storybook_fields
from automation.sync.inputs import touching_commits
from automation.sync.artifacts import write_json
from scripts.validate_docs import ATX_HEADING, BLOCK_QUOTES, LIST_MARKER, SYNC_LOG, code_span_end, escaped, strip_fences

DOCS = Path("apps/docs/content/docs")
LOG = SYNC_LOG
ATTR = re.compile(r"""(?P<name>[a-zA-Z][a-zA-Z0-9]*)\s*=\s*(?P<quote>['"])(?P<value>.*?)(?P=quote)""", re.DOTALL)
TAG = re.compile(r"<(?P<name>SourceRef|EvidenceStatus|StoryList)(?=\s)(?:[^'\"<>]|'[^']*'|\"[^\"]*\")*?/\s*>")
TOKENS = re.compile(r"`+|<(?:SourceRef|EvidenceStatus|StoryList)(?=\s)")
TABLE_RULE = re.compile(r"[ \t]*\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)+\|?[ \t]*")
BLOCK_RULE = re.compile(r"[ \t]*(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})")

BATCH_DECISIONS = {"publish": "발행 검토", "hold": "보류", "skip": "건너뜀"}
DOCUMENT_DECISIONS = {"review": "검토 필요", "hold": "보류", "unaffected": "영향 없음"}
NEXT_STEPS = {
    "publish": "검토 필요 문서의 설명을 새 근거와 대조하고 필요한 수정 사항을 반영한 뒤 PR을 검토하세요.",
    "hold": "누락된 근거의 위치를 다시 지정한 뒤 동기화를 다시 실행하세요.",
    "skip": "이 배치에서 검토할 문서는 없습니다.",
}
SOURCE_LAYERS = {
    "storybook": "Storybook", "component_prop": "프런트엔드", "endpoint": "API", "route": "API",
    "db_table": "데이터베이스", "db_view": "데이터베이스",
}
GIT_LAYERS = (
    ("데이터베이스", ("apps/platform-api/migrations/", "apps/platform-api/src/db/")),
    ("API", ("packages/sdk/contract-schemas/",)),
    ("백엔드", ("apps/platform-api/",)),
    ("프런트엔드", ("apps/platform-web/", "packages/feature/", "platform/")),
    ("Storybook", ("tooling/storybook/",)),
    ("테스트", ("apps/platform-e2e/",)),
)
EVIDENCE_STATES = {"changed": "변경", "moved": "이동", "unchanged": "그대로", "missing": "누락"}


def patches(text, edits):
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text


def tags(body):
    """Find literal tags while skipping fenced and inline Markdown code."""
    lines = re.split(r"(\r\n|\n|\r)", body)
    for index, visible in enumerate(strip_fences(body).split("\n")):
        if not visible:
            lines[index * 2] = " " * len(lines[index * 2])
    scan = "".join(lines)
    cursor = 0
    while token := TOKENS.search(scan, cursor):
        cursor = token.end()
        if escaped(scan, token.start()):
            continue
        if token[0].startswith("`"):
            if close := code_span_end(scan, token):
                cursor = close.end()
        elif match := TAG.match(body, token.start()):
            yield match
            cursor = match.end()


def claim_tags(body):
    """Group visible tags by Markdown table row, list item, or paragraph."""
    matches = list(tags(body))
    # Treat multiline attributes as part of the same line for block detection.
    masked = patches(body, [(tag.start(), tag.end(), "x" * len(tag[0])) for tag in matches if "\n" in tag[0]])
    visible = strip_fences(masked).split("\n")
    lines = re.split(r"(?<=\n)|(?<=\r)(?!\n)", masked)
    tags_iter = iter(matches)
    tag = next(tags_iter, None)
    offset = quote_depth = 0
    claim = None
    items = []
    blank = True
    table = False
    for line, content in zip(lines, visible):
        end = offset + len(line)
        quote = BLOCK_QUOTES.match(content)[0]
        depth = quote.count(">")
        content = content[len(quote):]
        indent = len(content) - len(content.lstrip(" "))
        if depth != quote_depth:
            items.clear()
            blank, table = True, False
            quote_depth = depth
        if not content.strip():
            blank, table = True, False
        elif ATX_HEADING.match(content) or BLOCK_RULE.fullmatch(content):
            items.clear()
            claim = offset
            blank, table = True, False
        elif marker := LIST_MARKER.match(content):
            while items and indent < items[-1][0]:
                items.pop()
            items.append((marker.end(), offset))
            claim, blank, table = offset, False, False
        elif content.lstrip().startswith("|") or TABLE_RULE.fullmatch(content) or (table and "|" in content):
            claim, blank, table = offset, False, True
        else:
            if blank or (items and any(indent >= width for width, _ in items)):
                while items and indent < items[-1][0]:
                    items.pop()
            if items:
                claim = items[-1][1]
            elif blank or table:
                claim = offset
            blank, table = False, False
        while tag is not None and tag.start() < end:
            yield claim, tag
            tag = next(tags_iter, None)
        offset = end


def ref_key(fields):
    if fields["kind"] == "git":
        lines = fields.get("lines")
        if lines:
            first, _, last = lines.partition("-")
            lines = (first, last or first)
        return ("git", fields["repo"].lower(), fields["rev"].lower(), fields["path"], lines)
    return ("storybook", fields["rev"].lower(), fields["storyId"])


def ref_fields(locator):
    if locator["kind"] == "git":
        return git_fields(locator)
    if locator["kind"] == "storybook":
        return storybook_fields(locator)
    defining = defining_git(locator)
    return git_fields(defining) if defining else None


def index_refs(documents):
    refs = {}
    for document in documents:
        for source in document["sources"]:
            before, after = ref_fields(source["old"]), ref_fields(source["new"])
            if before and after:
                key = ref_key(before)
                previous = refs.get(key)
                changed = source["classification"] == "changed"
                if previous and previous[0] != after:
                    # A specific Git range is the authority when a snapshot-derived
                    # reference starts at the same locator and relocates differently.
                    if source["kind"] != "git":
                        if previous[2] == "git":
                            refs[key] = previous[0], changed or previous[1], previous[2]
                            continue
                        raise ValueError("conflicting snapshot locators for a SourceRef")
                refs[key] = after, changed or bool(previous and previous[1]), source["kind"]
    return refs


def update_frontmatter(matter, node, updates, newline):
    edits = []
    for key, value in node.value:
        if key.value not in updates:
            continue
        replacement = updates.pop(key.value)
        start, end = value.start_mark.index, value.end_mark.index
        if replacement is None:
            start = matter.rfind("\n", 0, key.start_mark.index) + 1
            if end and matter[end - 1] == "\n":
                line_end = end
            else:
                next_line = matter.find("\n", end)
                line_end = len(matter) if next_line < 0 else next_line + 1
            edits.append((start, line_end, ""))
        else:
            if not isinstance(value, yaml.ScalarNode) or value.start_mark.line != value.end_mark.line:
                raise ValueError(f"expected single-line frontmatter field {key.value}")
            quote = value.style if value.style in {"'", '"'} else ""
            edits.append((start, end, quote + replacement + quote))
    matter = patches(matter, edits)
    return matter + "".join(f"{key}: {val}{newline}" for key, val in updates.items() if val is not None)


def repin_page(text, refs, repository, base, head, batch_date):
    opening = re.match(r"\A---(\r?\n)", text)
    if not opening:
        return text
    newline = opening[1]
    closing = re.compile(r"(?m)^---(?:\r?\n|$)").search(text, opening.end())
    if not closing:
        return text
    matter = text[opening.end():closing.start()]
    node = yaml.compose(matter, Loader=yaml.SafeLoader)
    if not isinstance(node, yaml.MappingNode):
        raise ValueError("expected frontmatter mapping")
    fields = {key.value: value.value for key, value in node.value}
    page_repo = fields.get("source_repository", "")
    body = text[closing.end():]
    edits = []
    changed_claims = set()
    badges = []
    found = rechecked = storybook = False
    for claim, tag in claim_tags(body):
        if tag["name"] == "StoryList":
            storybook = True
            continue
        attributes = {item["name"]: item for item in ATTR.finditer(tag[0])}
        props = {name: html.unescape(match["value"]) for name, match in attributes.items()}
        if tag["name"] == "EvidenceStatus":
            if props.get("status") == "verified":
                start, end = attributes["status"].span("value")
                badges.append((claim, tag.start() + start, tag.start() + end))
            continue
        kind = props.get("kind")
        if kind == "git" and props.get("repo", "").lower() != repository.lower():
            continue
        if kind not in {"git", "storybook"}:
            continue
        if kind == "storybook" and page_repo and page_repo.lower() != repository.lower():
            continue
        # A Storybook tag has no repository attribute. Use page provenance or a bundle match.
        key = ref_key(props)
        match = refs.get(key)
        if kind == "storybook" and not page_repo and match is None:
            continue
        if props.get("batchRev", props["rev"]).lower() != base or match is None:
            raise ValueError(f"SourceRef has no matching base bundle source: {key!r}")
        found = True
        relocated, changed, source_kind = match
        storybook |= source_kind == "storybook"
        if changed:
            changed_claims.add(claim)
        elif source_kind != "storybook":
            rechecked = True
        updates = {name: value for name, value in relocated.items()
                   if name in {"rev", "batchRev", "path", "lines"} and props.get(name) != value}
        if changed and props.get("status") != "unknown":
            updates["status"] = "unknown"
        for name, value in updates.items():
            if name in attributes:
                start, end = attributes[name].span("value")
                edits.append((tag.start() + start, tag.start() + end, attribute(value)))
        additions = "".join(f' {name}="{attribute(value)}"' for name, value in updates.items() if name not in attributes)
        if additions:
            start = tag.start() + tag[0].rfind("/")
            # Insert before the closing whitespace to preserve its layout.
            while body[start - 1] in " \t\r\n":
                start -= 1
            edits.append((start, start, additions))

    if not found and page_repo.lower() != repository.lower():
        return text
    if page_repo and page_repo.lower() != repository.lower():
        raise ValueError("page provenance disagrees with its Git SourceRef")
    updates = {"source_revision": head}
    if not page_repo:
        updates["source_repository"] = repository
    if changed_claims:
        updates.update(status="draft", verified_at=None)
        edits.extend((start, end, "unknown") for claim, start, end in badges if claim in changed_claims)
    elif rechecked and not storybook and "verified_at" in fields:
        updates["verified_at"] = batch_date
    matter = update_frontmatter(matter, node, updates, newline)
    return text[:opening.end()] + matter + closing[0] + patches(body, edits)


def document_slug(doc_id):
    slug = doc_id.replace("/", "-")
    if len(slug) > 150:
        slug = f"{slug[:137]}-{hashlib.sha256(doc_id.encode()).hexdigest()[:12]}"
    return slug


def summary_proposal(impact, document, bundle, *, historical=False):
    batch = impact["batch_date"]
    doc_slug = document_slug(document["doc_id"])
    suffix = f"-{impact['head']}" if historical else ""
    relative = LOG / f"{batch}-{doc_slug}{suffix}.mdx"
    claims = []
    for source in document["sources"]:
        if source["classification"] != "changed":
            continue
        touched = touching_commits(source, impact["commits"])
        commits = " / ".join(
            f"{commit['sha'][:7]} {commit['subject']}"
            + (" (" + ", ".join(f"PR #{pr}" for pr in commit["pr_numbers"]) + ")" if commit["pr_numbers"] else "")
            for commit in touched
        )
        text = f"{source['ref']} 근거가 변경되었습니다. 새 위치: {source['new']['locator']}."
        text += f" 관련 커밋: {commits}." if commits else " 관련 경로를 수정한 커밋을 확인하지 못했습니다."
        claims.append(dict(text=text, source_refs=[source["ref"]]))
    proposal = {
        "doc_id": relative.with_suffix("").as_posix(),
        "bundle_id": bundle["bundle_id"], "title": f"{batch} 근거 변경 · {doc_slug[:120]}",
        "status": "draft", "source_revision": impact["head"],
        "sections": [{"heading": "변경된 근거와 관련 커밋", "claims": claims}],
        "unknowns": ["큐레이션 문서의 설명이 새 근거와 일치하는지 검토가 필요합니다."],
        "review_required": True,
    }
    if impact["storybook"]["carried_forward"]:
        observed = impact["storybook"]["observed_revision"][:7]
        proposal["unknowns"].append(f"Storybook 배포 관측 {observed} · 배치 {impact['head'][:7]}에서 재검증하지 않음")
    proposal_bundle = dict(bundle, target_doc_id=proposal["doc_id"])
    return relative, proposal, proposal_bundle


def source_layer(source):
    kind = source["kind"]
    if kind != "git":
        return SOURCE_LAYERS.get(kind, "기타")
    path = (source["new"] or source["old"])["path"]
    return next((layer for layer, prefixes in GIT_LAYERS if path.startswith(prefixes)), "기타")


def render_sync_log(impact, proposal, bundle, model_sections=""):
    """Render the inspected batch summary above closed evidence and model details."""
    rendered = render_proposal(proposal, bundle)
    frontmatter, boundary, detail = rendered.partition("\n---\n")
    decision = impact["decision"]
    lines = [
        "## 동기화 요약", "",
        f"- **플랫폼 검사 범위** {escape_text(impact['repository'])} "
        f"{impact['base'][:7]} → {impact['head'][:7]} (커밋 {len(impact['commits'])}개)",
        f"- **배치 결정** {BATCH_DECISIONS[decision]}", "",
    ]
    for document in impact["documents"]:
        counts = defaultdict(Counter)
        for source in document["sources"]:
            counts[source_layer(source)][source["classification"]] += 1
        label = DOCUMENT_DECISIONS[document["decision"]]
        lines.append(f"- **{escape_text(document['doc_id'])}** · {label}")
        for layer, tally in sorted(counts.items()):
            totals = " / ".join(f"{name} {tally[state]}" for state, name in EVIDENCE_STATES.items()
                                if state != "missing" or tally[state])
            lines.append(f"  - {layer} · {totals}")
    lines.extend(["", f"**담당자가 할 일** {NEXT_STEPS[decision]}", "",
                  "<details>", "<summary>근거 상세와 검토 의견</summary>", ""])
    return frontmatter + boundary + "\n" + "\n".join(lines) + detail + model_sections + "\n</details>\n"


def change_summary(root, tree, impact, document, bundle, run_dir):
    relative, proposal, proposal_bundle = summary_proposal(impact, document, bundle)
    if (root / DOCS / relative).exists():
        # A second batch on the same date can follow a merged sync PR.
        relative, proposal, proposal_bundle = summary_proposal(impact, document, bundle, historical=True)
    slug = relative.stem
    artifact = run_dir / "proposals" / slug
    if artifact.exists() or (root / DOCS / relative).exists():
        raise ValueError("sync-log slugs collide")
    page = tree / DOCS / relative
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(render_sync_log(impact, proposal, proposal_bundle), encoding="utf-8")
    write_json(artifact / "proposal.json", proposal)
    write_json(artifact / "bundle.json", proposal_bundle)
    return slug


def sync_log_navigation(root, tree, slugs):
    meta_path = DOCS / LOG / "meta.json"
    meta = vc.read_json(root / meta_path) if (root / meta_path).exists() else {"title": "일일 동기화 기록", "pages": []}
    meta["pages"] = sorted(set(meta["pages"]) | set(slugs), reverse=True)
    write_json(tree / meta_path, meta)

    index_path = DOCS / LOG.parent / "index.mdx"
    candidate = tree / index_path
    original = (candidate if candidate.exists() else root / index_path).read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in original else "\n"
    # A direct link stays reachable even in a manually ordered parent folder.
    block = f"- [최근 일일 동기화 기록](/docs/{LOG.as_posix()}/{meta['pages'][0]})"
    existing = r"(?m)^- \[최근 일일 동기화 기록\]\(/docs/decisions-operations/sync-log/[^)]+\)(?=\r?$)"
    if re.search(existing, original):
        updated = re.sub(existing, block, original)
    else:
        updated = original + (newline if original.endswith(newline) else newline * 2) + block + newline
    candidate.parent.mkdir(parents=True, exist_ok=True)
    candidate.write_bytes(updated.encode("utf-8"))
    parent_meta = DOCS / LOG.parent / "meta.json"
    if (root / parent_meta).is_file():
        parent = vc.read_json(root / parent_meta)
        if "pages" in parent and "sync-log" not in parent["pages"]:
            parent["pages"].append("sync-log")
            write_json(tree / parent_meta, parent)
