"""Render validated documentation data as inert Markdown and allowlisted MDX."""

import json
import re
import unicodedata

from automation.collectors.bundle import vc


def validate_shape(data, schema):
    validator = vc.Draft202012Validator(
        vc.read_json(vc.SCHEMAS / f"{schema}.schema.json"), format_checker=vc.FORMATS
    )
    issues = vc.schema_issues(data, schema, validator)
    if issues:
        raise ValueError(", ".join(issues))


def one_line(value):
    value = re.sub(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", value)
    return "".join(" " if unicodedata.category(c) in {"Cc", "Cs", "Zl", "Zp"} else c for c in value)


def escape_text(value):
    # Character references are decoded into text after Markdown and MDX parsing.
    # The Fumadocs GFM parser auto-links decoded text. Break its URL and email
    # triggers with an invisible word joiner to preserve the displayed copy.
    text = re.sub(r"(?i)(https?)(?=://)|www(?=\.)|@", lambda m: m[0] + "\u2060", one_line(value))
    return re.sub(r"[^\w\s]|_", lambda match: f"&#{ord(match[0])};", text)


def attribute(value):
    return re.sub(r"""[&"'<>\r\n\t]""", lambda match: f"&#{ord(match[0])};", value)


def source_tag(**fields):
    return "<SourceRef " + " ".join(
        f'{key}="{attribute(value)}"' for key, value in fields.items()
    ) + " />"


def git_fields(source):
    fields = dict(kind="git", repo=source["repository"], rev=source["revision"], path=source["path"])
    if "start_line" in source:
        fields["lines"] = f"L{source['start_line']}"
        if "end_line" in source:
            fields["lines"] += f"-L{source['end_line']}"
    return fields


def storybook_fields(source):
    batch = source["revision"]
    observed = source.get("observed_revision", batch)
    fields = dict(kind="storybook", storyId=source["story_id"], rev=observed)
    if observed != batch:
        fields["batchRev"] = batch
    return fields


def defining_git(source):
    # Git-derived route, table and view entries record a file with line coordinates.
    match = re.fullmatch(r"(.+)#L([1-9]\d*)(?:-L([1-9]\d*))?", source["locator"])
    if source["kind"] not in {"git", "storybook", "document", "affine"} and match:
        path, start, end = match.groups()
        fields = dict(repository=source["repository"], revision=source["revision"], path=path, start_line=int(start))
        if end:
            fields["end_line"] = int(end)
        return fields
    return None


def render_source(source):
    if source["kind"] == "git":
        return source_tag(**git_fields(source))
    if source["kind"] == "storybook":
        return source_tag(**storybook_fields(source))
    locator = one_line(source["locator"])
    # A longer backtick delimiter keeps any backticks in the locator inside the code span.
    delimiter = "`" * (1 + max(map(len, re.findall(r"`+", locator)), default=0))
    rendered = f"{delimiter} {locator} {delimiter}"
    defining = defining_git(source)
    if defining:
        rendered += " " + source_tag(**git_fields(defining))
    return rendered


def verdict_statuses(proposal, verdicts):
    statuses = {}
    for verdict in verdicts or ():
        validate_shape(verdict, "review_verdict")
        result = vc.ValidationResult()
        vc.validate_verdict(verdict, proposal, result)
        if result.issues or any(verdict[key] != proposal[key] for key in ("doc_id", "bundle_id", "source_revision")):
            raise ValueError("review verdict does not address this proposal")
        index = verdict["section_index"], verdict["claim_index"]
        claim = proposal["sections"][index[0]]["claims"][index[1]]
        if not set(verdict["source_refs"]) <= set(claim["source_refs"]):
            raise ValueError("review verdict cites evidence outside its claim")
        value = verdict["verdict"]
        if value == "verified" and (
            verdict["reviewer"]["kind"] not in {"human", "deterministic"}
            or set(verdict["source_refs"]) != set(claim["source_refs"])
        ):
            value = "inferred"
        if value == "needs_revision":
            value = "inferred"
        # Multiple verdicts for the same claim resolve conservatively.
        rank = ("verified", "inferred", "unknown", "blocked")
        statuses[index] = max(value, statuses.get(index, "verified"), key=rank.index)
    return statuses


def render_proposal(proposal, bundle, verdicts=None) -> str:
    validate_shape(proposal, "doc_proposal")
    validate_shape(bundle, "source_bundle")
    if (proposal["bundle_id"], proposal["doc_id"], proposal["source_revision"]) != (
        bundle["bundle_id"], bundle["target_doc_id"], bundle["revision"]
    ):
        raise ValueError("proposal does not match its bundle")
    sources = {source["ref"]: source for source in bundle["sources"]}
    if len(sources) != len(bundle["sources"]):
        raise ValueError("duplicate bundle source ref")
    statuses = verdict_statuses(proposal, verdicts)
    # A JSON string is a single quoted YAML-compatible scalar.
    title = json.dumps(one_line(proposal["title"]).strip() or "변경 요약", ensure_ascii=False)
    lines = [
        "---", f"title: {title}", "status: draft",
        f"source_repository: {bundle['repository']}", f"source_revision: {bundle['revision']}", "---",
    ]
    for section_index, section in enumerate(proposal["sections"]):
        lines.extend(["", "## " + escape_text(section["heading"])])
        for claim_index, claim in enumerate(section["claims"]):
            if any(ref not in sources for ref in claim["source_refs"]):
                raise ValueError("proposal refers to an unknown bundle source")
            refs = " ".join(render_source(sources[ref]) for ref in claim["source_refs"])
            status = statuses.get((section_index, claim_index), "inferred")
            lines.append(f'- {escape_text(claim["text"])} {refs} <EvidenceStatus status="{status}" />')
    if proposal["unknowns"]:
        lines.extend(["", "## 미확인", *("- " + escape_text(item) for item in proposal["unknowns"])])
    return "\n".join(lines) + "\n"


def render_model_sections(proposal, bundle, verdicts, missing, draft_model, review_model, reason):
    """Render model prose and review notes with no verified status."""
    sources = {item["ref"]: item for item in bundle["sources"]}
    lines = ["", "## 모델 초안", f"- 작성 모델: {escape_text(draft_model)}"]
    if review_model:
        lines.append(f"- 근거 검토 모델: {escape_text(review_model)}")
    else:
        lines.append(f"- 독립 검토 없음 ({escape_text(reason)})")
    reviews = {(item["section_index"], item["claim_index"]): item for item in verdicts}
    for section_index, section in enumerate(proposal["sections"]):
        lines.extend(["", "### " + escape_text(section["heading"])])
        for claim_index, claim in enumerate(section["claims"]):
            verdict = reviews.get((section_index, claim_index))
            kind = verdict["verdict"] if verdict else None
            state = {"blocked": "blocked", "unknown": "unknown", "needs_revision": "unknown"}.get(kind, "inferred")
            refs = " ".join(render_source(sources[ref]) for ref in claim["source_refs"])
            lines.append(f'- {escape_text(claim["text"])} {refs} <EvidenceStatus status="{state}" />')
            if verdict is None:
                lines.append("  - 독립 검토를 거치지 않은 주장입니다.")
            else:
                if note := verdict.get("note"):
                    lines.append(f"  - 검토 의견: {escape_text(note)}")
                if correction := verdict.get("suggested_correction"):
                    lines.append(f"  - 수정 제안: {escape_text(correction)}")
    if proposal["unknowns"] or missing:
        lines.extend(["", "### 미확인", *("- " + escape_text(item) for item in proposal["unknowns"] + missing)])
    return "\n".join(lines) + "\n"
