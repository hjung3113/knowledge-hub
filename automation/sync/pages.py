"""Byte-preserving patches to curated MDX and deterministic sync-log pages."""

import hashlib
import re
from collections import Counter, defaultdict
from pathlib import Path

from automation.collectors.bundle import vc
from automation.render import attribute, escape_text, render_proposal, storybook_fields
from automation.sync.inputs import touching_commits
from automation.sync.page_evidence import citation_identity, citation_label, diagram_evidence, rendered_evidence
from automation.verification import bound_to_bundle, claim_changes, compare_claims, patches, reviewed_status, set_page_fields
from automation.sync.artifacts import write_json
from scripts.source_refs import defining_git, git_fields, git_ref_key
from scripts.validate_docs import SYNC_LOG, legend_badge, literal_attributes

DOCS = Path("apps/docs/content/docs")
LOG = SYNC_LOG
ATTR = re.compile(r"""(?P<name>[a-zA-Z][a-zA-Z0-9]*)\s*=\s*(?P<quote>['"])(?P<value>.*?)(?P=quote)""", re.DOTALL)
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


def ref_key(fields):
    if fields["kind"] == "git":
        return git_ref_key(fields)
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
            before = ref_fields(source["old"])
            after = ref_fields(source["new"]) if source["new"] else None
            if before is None:
                continue
            key = ref_key(before)
            previous = refs.get(key)
            direct = source["kind"] in {"git", "storybook"}
            if previous is not None:
                previous_fields, previous_kind = previous
                if previous_kind == "git" and not direct:
                    continue
                if not direct and after != previous_fields:
                    raise ValueError("conflicting snapshot locators for a SourceRef")
            refs[key] = after, source["kind"]
    return refs


def source_edits(page, node, updates):
    start, end = page.bounds(node)
    tag = page.text[start:end]
    attributes = {item["name"]: item for item in ATTR.finditer(tag)}
    edits = []
    for name, value in updates.items():
        if name in attributes:
            first, last = attributes[name].span("value")
            edits.append((start + first, start + last, attribute(value)))
    additions = "".join(f' {name}="{attribute(value)}"' for name, value in updates.items() if name not in attributes)
    if additions:
        insert = start + len(tag[:tag.rfind("/")].rstrip())
        edits.append((insert, insert, additions))
    return edits


def authored_claim(page):
    body = re.split(r"(?m)^---\r?\n", page.text, maxsplit=2)[-1]
    prose = {key: value for key, value in page.fields.items()
             if key not in {"status", "verified_at", "source_revision"}}
    return prose, body


def repin_page(page, prior, relative, refs, impact, before, after, *, relocate_diagram=None, report_only=False):
    """Patch only this page's consumed evidence and its affected claim badges."""
    fields = page.fields
    repository, base, head = (impact[k] for k in ("repository", "base", "head"))
    page_repo = fields.get("source_repository", "")
    if page_repo and page_repo.lower() != repository.lower():
        return page.text, {}, []
    old_resolver, old_bundle, base_blobs = before
    new_resolver, new_bundle, head_blobs = after
    old_sources = old_bundle["sources"] if old_bundle else []
    new_sources = new_bundle["sources"] if new_bundle else []
    old_keys = defaultdict(list)
    for source in old_sources:
        if attrs := ref_fields(source):
            old_keys[ref_key(attrs)].append(source)
    feature = fields.get("feature_bundle")
    prior_bound = prior and bound_to_bundle(prior.fields, old_bundle, feature)
    prior_claims = set(prior.claim_approvals().values()) if prior_bound else set()
    candidate_claims = page.claim_approvals()
    swatch = legend_badge(relative.relative_to(DOCS), page.tree)
    claims = defaultdict(list)
    diagram_issues = []
    elements = []
    found = bool(page_repo)
    for claim, node in page.elements():
        tag = node["name"]
        props = literal_attributes(node)
        claim_id = id(claim)
        if tag == "LikeC4":
            if found and not report_only:
                old = diagram_evidence(props, old_resolver, repository, base, base_blobs, relocate=relocate_diagram)
                new = diagram_evidence(props, new_resolver, repository, head, head_blobs)
                claims[claim_id].extend(compare_claims(None, None, old, new).items())
                diagram_issues.extend(label for label, identity in new if identity is None)
            continue
        if tag in {"StoryList", "PropsTable"}:
            if not found:
                continue
            if not report_only:
                old = rendered_evidence(tag, props, old_resolver, old_bundle, base_blobs)
                new = rendered_evidence(tag, props, new_resolver, new_bundle, head_blobs)
                claims[claim_id].extend((reason, locators) for reason, locators in
                                        compare_claims(None, None, old, new).items())
            continue
        if tag == "EvidenceStatus":
            if node is not swatch and props.get("status") == "verified":
                elements.append((claim, node, props, {}, False))
            continue
        kind = props.get("kind")
        if kind not in {"git", "storybook"} or (kind == "git" and props["repo"].lower() != repository.lower()):
            continue
        key = ref_key(props)
        if kind == "storybook" and not page_repo and key not in refs:
            continue
        found = True
        if props.get("batchRev", props["rev"]).lower() != base or key not in refs:
            raise ValueError(f"SourceRef has no matching base bundle source: {key!r}")
        relocated, authority = refs[key]
        if report_only and relocated is not None:
            continue
        old = citation_identity(props, base_blobs, old_sources)
        new = citation_identity(relocated, head_blobs, new_sources) if relocated else None
        # Pages without a previous bundle can advance their coordinates but cannot carry approval.
        if kind == "storybook" and not old_bundle and relocated:
            old = new = props["rev"]
        label = " → ".join(dict.fromkeys(citation_label(ref) for ref in (props, relocated) if ref))
        own_changes = claim_changes(None, None, [(label, old, new)])
        if old_bundle and not any(source["kind"] == authority and (
            authority != "git" or source["content_hash"] == old
        ) for source in old_keys[key]):
            own_changes["citation could not be resolved"] = [label]
        claims[claim_id].extend(own_changes.items())
        updates = {name: value for name, value in (relocated or {}).items()
                   if name in {"rev", "batchRev", "path", "lines"} and props.get(name) != value}
        elements.append((claim, node, props, updates, bool(own_changes)))
    if not found:
        return page.text, {}, []

    edits = []
    page_changes = defaultdict(list)
    for claim, node, props, updates, changed_source in elements:
        affected = claims[id(claim)] if node["name"] == "EvidenceStatus" or changed_source else []
        if (props.get("status") == "verified"
                and candidate_claims.get(id(node)) not in prior_claims):
            reason = "published claim text changed" if prior_bound else "invalid prior status record"
            affected = [*affected, (reason, [])]
        if affected and (props.get("status") == "verified" or changed_source):
            updates["status"] = "unknown"
            if props.get("status") == "verified":
                for reason, labels in affected:
                    page_changes[reason].extend(labels)
        edits.extend(source_edits(page, node, updates))

    updates = {"source_revision": head}
    if not page_repo:
        updates["source_repository"] = repository
    if fields.get("status") in {"reviewed", "verified"}:
        status = reviewed_status(prior.fields, old_bundle, feature) if prior else None
        if not status or status[0] != fields["status"] or fields.get("source_revision") != base:
            page_changes["invalid prior status record"]
        if prior:
            for reason, labels in claim_changes(authored_claim(prior), authored_claim(page), ()).items():
                page_changes[reason].extend(labels)
        for affected in claims.values():
            for reason, labels in affected:
                page_changes[reason].extend(labels)
        if page_changes:
            updates.update(status="draft", verified_at=None)
        elif fields.get("verified_at") != status[1]:
            updates["verified_at"] = status[1]
    elif "verified_at" in fields:
        updates["verified_at"] = None
    if report_only:
        return page.text, page_changes, []
    return set_page_fields(patches(page.text, edits), updates), page_changes, sorted(set(diagram_issues))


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
    sections = [{"heading": "변경된 근거와 관련 커밋", "claims": claims}] if claims else []
    if additions := document.get("added_sources"):
        sections.append({"heading": "추가된 근거", "claims": [
            dict(text=f"{source['component']}.{source['prop']} 속성 근거가 추가되었습니다.",
                 source_refs=[source["ref"]]) for source in additions
        ]})
    proposal = {
        "doc_id": relative.with_suffix("").as_posix(),
        "bundle_id": bundle["bundle_id"], "title": f"{batch} 근거 변경 · {doc_slug[:120]}",
        "status": "draft", "source_revision": impact["head"],
        "sections": sections,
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
    return (frontmatter + boundary + "\n" + sync_overview(impact)
            + "\n<details>\n<summary>근거 상세와 검토 의견</summary>\n"
            + detail + model_sections + "\n</details>\n")


def sync_overview(impact):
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
        if additions := document.get("added_sources"):
            lines.append("  - 추가된 근거")
            lines.extend(f"    - {escape_text(source['ref'])} · {escape_text(source['locator'])}"
                         for source in additions)
    if demotions := impact.get("page_demotions"):
        lines.extend(["", "### 재검토할 페이지", "", *demotion_lines(demotions)])
    lines.extend(["", f"**담당자가 할 일** {NEXT_STEPS[decision]}", ""])
    return "\n".join(lines)


def demotion_lines(demotions):
    lines = []
    for item in demotions:
        location = item["page"]
        if claim_id := item.get("claim_id"):
            location += f" § {claim_id}"
        lines.append(f"- {escape_text(location)} · {escape_text(item['reason'])}")
        lines.extend(f"  - {escape_text(locator)}" for locator in item["citations"])
    return lines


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


def batch_demotion_log(root, tree, impact):
    batch, head = impact["batch_date"], impact["head"]
    slug = f"{batch}-status-review-{head}"
    relative = DOCS / LOG / f"{slug}.mdx"
    if (root / relative).exists():
        raise ValueError("sync-log slugs collide")
    page = tree / relative
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(
        f"---\ntitle: {batch} 상태 검토\nstatus: draft\nsource_revision: {head}\n"
        f"source_repository: {impact['repository']}\n---\n\n" + sync_overview(impact),
        encoding="utf-8",
    )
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
