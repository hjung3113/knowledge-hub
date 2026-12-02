"""Settle credit usage and propose rolling audit records for human review."""

import os
import re
from datetime import datetime
from pathlib import Path

from automation.collectors.bundle import vc
from automation.collectors.snapshot import dump_json
from automation.credit.audit import CREDIT_AUDIT, compare_page
from automation.published import published_tree
from automation.render import escape_text, validate_shape
from automation.sync.artifacts import ATLAS
from automation.sync.draft import artifact_names, read_optional, reusable
from automation.sync.evidence import Evidence, bundles_in, read_impact, verify_manifest
from automation.sync.journal import find_entry, journal_history, remote_journal_tip
from automation.sync.model_output import validate_proposal, validate_review
from automation.sync.pages import DOCS, document_slug
from automation.sync.publish import (
    BOT_CONFIG, DEFAULT_REPO, Runner, batch_branch, checkout_batch, persist_usage, stage_tree, update_pr,
)
from automation.sync.publish_models import read_status
from scripts.validate_docs import extract_mdx, is_hidden

AUDITS = ATLAS / "audits"
CREDIT_PATH = re.compile(
    r"atlas/(?:audits/[a-z0-9][a-z0-9_-]*|"
    r"proposals/credit/[0-9]{4}-[0-9]{2}-[0-9]{2}-[a-z0-9][a-z0-9_-]*(?:\.(?:review|receipt))?)\.json"
)
PAGE_REF_FIELDS = {
    "git": ("kind", "repo", "rev", "path", "lines"),
    "storybook": ("kind", "rev", "batchRev", "storyId"),
    "document": ("kind", "url"),
}
ACTIONS = {
    "unsupported": "게시 문서에서 근거를 다시 확인할 주장",
    "needs_revision": "수정 필요",
    "unknown": "판단 보류",
    "blocked": "검토 차단",
    "missing_evidence": "근거 누락",
}


def checked_credit_path(value):
    if not CREDIT_PATH.fullmatch(value):
        raise ValueError("unmanaged credit output")
    return Path(value)


def published_pages(root, bundles):
    """Find all pinned portal pages for the selected spec IDs at the inspected Hub commit."""
    pages = {doc_id: [] for doc_id in bundles}
    with published_tree(root) as (tree, _):
        names = {}
        for path in sorted((tree / ATLAS / "specs").glob("*.json")):
            spec = vc.read_json(path)
            doc_id = spec.get("target_doc_id")
            if doc_id in bundles:
                bundle = bundles[doc_id]
                fields = ("bundle_id", "revision", "repository")
                if any(spec[key] != bundle[key] for key in fields) or doc_id in names.values():
                    raise ValueError("audit bundle does not match a unique published spec")
                names[path.stem] = doc_id
        candidates = {}
        for path in sorted((tree / DOCS).rglob("*.mdx")):
            relative = path.relative_to(tree / DOCS)
            if is_hidden(relative):
                continue
            text = path.read_text(encoding="utf-8")
            if "feature_bundle" in text:
                candidates[relative.as_posix()] = text
    for (path, text), parsed in zip(candidates.items(), extract_mdx(list(candidates.values())), strict=True):
        if "error" in parsed:
            raise ValueError("published audit page could not be parsed")
        fields = parsed["data"]
        if doc_id := names.get(fields.get("feature_bundle")):
            bundle = bundles[doc_id]
            if fields.get("source_revision") != bundle["revision"] or vc.repository_key(
                fields.get("source_repository", "")
            ) != vc.repository_key(bundle["repository"]):
                raise ValueError("published audit page does not match bundle pin")
            pages[doc_id].append((path, text, parsed))
    if any(not items for items in pages.values()):
        raise ValueError("audited document has no pinned published page")
    return pages


def page_actions(pages, proposal, review, bundle):
    actions = []
    for index, (path, text, parsed) in enumerate(pages):
        for action in compare_page(text, parsed, proposal, review, bundle=bundle):
            if action["reason"] == "unsupported":
                refs = [{key: ref[key] for key in PAGE_REF_FIELDS[ref["kind"]] if key in ref}
                        for ref in action["source_refs"]]
                actions.append(dict(action, page=path, source_refs=refs))
            elif index == len(pages) - 1:
                # Proposal actions are identical across pages. Emit them once, after the page actions.
                actions.append(action)
    actions.extend({"reason": "missing_evidence", "evidence_index": index}
                   for index in range(len(review["missing_evidence"])))
    return actions


def settled_entry(journal, impact, doc, stage, value):
    entry = find_entry(journal, impact, doc, stage, spec=CREDIT_AUDIT)
    if not reusable(entry, value) or not entry.get("reservation_owner"):
        raise ValueError("audit output does not match a settled journal entry")
    return entry


def validate_audit_outputs(journal, impact, doc, proposal, review, *, bundle=None, sensitivity=None):
    drafted = settled_entry(journal, impact, doc, "draft", proposal)
    reviewed = settled_entry(journal, impact, doc, "review", review)
    if drafted["sensitivity"] != reviewed["sensitivity"] or (
        sensitivity is not None and drafted["sensitivity"] != sensitivity
    ):
        raise ValueError("audit sensitivity does not match the settled journal")
    if bundle is None:
        # The settled hash binds the original bundle-checked output even after its input artifact expires.
        validate_shape(proposal, "doc_proposal")
        if (proposal["doc_id"], proposal["source_revision"]) != (doc["doc_id"], impact["head"]):
            raise ValueError("proposal coordinates do not match prior audit")
    else:
        validate_proposal(proposal, bundle)
    validate_review(review["verdicts"], review["missing_evidence"], proposal, reviewed["model"])
    return {
        "audited_at": reviewed["recorded_at"],
        "models": {"draft": drafted["model"], "review": reviewed["model"]},
        "verdicts": [{key: item[key] for key in ("section_index", "claim_index", "verdict")}
                     for item in review["verdicts"]],
    }


def audit_files(run_dir, draft_dir, root, impact, journal, docs):
    bundles = bundles_in(run_dir, impact)
    pages = published_pages(root, {doc["doc_id"]: bundles[doc["doc_id"]] for doc in docs})
    evidence = Evidence(run_dir, root, impact)
    files, records = {}, {}
    for doc in docs:
        doc_id = doc["doc_id"]
        bundle = bundles[doc_id]
        slug = document_slug(doc_id)
        path = draft_dir / slug
        proposal = read_optional(path / "proposal.json")
        review = {"verdicts": read_optional(path / "verdicts.json"),
                  "missing_evidence": read_optional(path / "missing-evidence.json")}
        _, sensitivity = evidence.checked_payload(doc, bundle, CREDIT_AUDIT.payload)
        summary = validate_audit_outputs(journal, impact, doc, proposal, review, bundle=bundle, sensitivity=sensitivity)
        paths = artifact_names(impact, doc, spec=CREDIT_AUDIT)
        record = {
            "doc_id": doc_id,
            "pin": impact["head"],
            **summary,
            "actions": page_actions(pages[doc_id], proposal, review, bundle),
            "artifacts": dict(zip(("proposal", "review", "receipt"), (path.as_posix() for path in paths))),
        }
        validate_shape(record, "credit_audit_record")
        record_path = AUDITS / f"{slug}.json"
        records[record_path] = record
        for relative, value in zip((*paths, record_path), (proposal, review, {"input_hash": impact["input_hash"]}, record)):
            files[relative] = dump_json(value).encode("utf-8")
    return files, records


def prior_blob(runner, ref, path):
    entry = runner.git("ls-tree", "--full-tree", ref, "--", path.as_posix()).stdout
    if not entry:
        return None
    if not entry.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError("prior audit output is not a regular file")
    return runner.git("show", f"{ref}:{path.as_posix()}").stdout


def carry_audits(runner, branch, impact, journal, prior, files, records):
    # checkout_batch may rebuild HEAD from the current default tree. Read the
    # earlier outputs from the remote-tracking batch tip in either case.
    ref = f"refs/remotes/origin/{branch}"
    for path in sorted(relative for relative in prior if relative.parent == AUDITS):
        text = prior_blob(runner, ref, path)
        if text is None:
            continue
        record = vc.parse_json(text)
        validate_shape(record, "credit_audit_record")
        if path.stem != document_slug(record["doc_id"]):
            raise ValueError("prior audit record filename does not match doc_id")
        if current := records.get(path):
            if current["doc_id"] != record["doc_id"]:
                raise ValueError("audit documents share a record path")
            if datetime.fromisoformat(current["audited_at"]) > datetime.fromisoformat(record["audited_at"]):
                continue
        paths = artifact_names(impact, record, spec=CREDIT_AUDIT)
        if record["artifacts"] != dict(zip(("proposal", "review", "receipt"), (item.as_posix() for item in paths))):
            raise ValueError("prior audit record has mismatched artifact paths")
        blobs, values = {}, []
        for artifact in paths:
            contents = prior_blob(runner, ref, artifact)
            value = vc.parse_json(contents) if contents is not None else None
            if not isinstance(value, dict):
                raise ValueError("prior audit artifact is missing or invalid")
            values.append(value)
            blobs[artifact] = contents.encode("utf-8")
        proposal, review, receipt = values
        input_hash = receipt.get("input_hash")
        if set(receipt) != {"input_hash"} or not isinstance(input_hash, str) or not re.fullmatch(
            r"sha256:[0-9a-f]{64}", input_hash
        ):
            raise ValueError("invalid prior audit receipt")
        original = dict(repository=impact["repository"], input_hash=input_hash, head=record["pin"], base=record["pin"])
        summary = validate_audit_outputs(journal, original, record, proposal, review)
        if any(record[key] != value for key, value in summary.items()):
            raise ValueError("prior audit record summary does not match the settled outputs")
        files.update(blobs)
        records[path] = record
        files[path] = text.encode("utf-8")


def pr_body(records, gates):
    lines = ["## 여유 크레딧 증거 감사", "", "감사 기록을 검토한 뒤 병합해 주세요."]
    for path, record in sorted(records.items()):
        lines.extend(("", f"### {escape_text(record['doc_id'])}", "", f"- 근거 SHA `{record['pin']}`",
                      f"- 전체 조치 목록과 산출물 경로는 `{path}`에서 확인할 수 있습니다.", "", "#### 조치 목록"))
        actions = record["actions"]
        preview_budget = 48_000 // len(records)
        shown = 0
        for action in actions:
            reason = action["reason"]
            label = ACTIONS[reason]
            if reason == "missing_evidence":
                line = f"- {label} #{action['evidence_index'] + 1} (검토 JSON 참고)"
            else:
                locator = (f" (`{action['page']}:{action['line']}`)" if reason == "unsupported" else
                           f" (섹션 {action['section_index'] + 1}, 주장 {action['claim_index'] + 1})")
                text = action["text"]
                preview = text if len(text) <= 160 else text[:157] + "…"
                line = f"- {label}{locator} · {escape_text(preview)}"
            preview_budget -= len(line.encode("utf-8")) + 1
            if preview_budget < 0:
                break
            lines.append(line)
            shown += 1
        if not actions:
            lines.append("- 조치 항목 없음")
        elif shown < len(actions):
            lines.append(f"- 나머지 {len(actions) - shown}건은 전체 조치 목록에서 확인해 주세요.")
    lines.extend(("", "## 통과한 검사", "", *(f"- {gate}" for gate in gates)))
    return "\n".join(lines) + "\n"


def active_pr(runner, repository, default, branch):
    result = runner.gh("pr", "list", "--repo", repository, "--state", "open", "--head", branch, "--base", default,
                       "--json", "number,url,headRefName,baseRefName,isCrossRepository")
    matches = [pr for pr in vc.parse_json(result.stdout) if not pr["isCrossRepository"]
               and pr["headRefName"] == branch and pr["baseRefName"] == default]
    if len(matches) > 1:
        raise ValueError("multiple open audit pull requests for the batch branch")
    return matches[0] if matches else None


def publish(run_dir, root, *, draft_dir=None, journal_only=False, runner=None):
    if not CREDIT_AUDIT.enabled("publish"):
        return
    run_dir, root = run_dir.absolute(), root.resolve()
    draft_dir = draft_dir.absolute() if draft_dir is not None else run_dir / CREDIT_AUDIT.draft_directory
    runner = runner or Runner(root)
    impact = read_impact(run_dir)
    verify_manifest(impact, os.environ.get("SYNC_INSPECT_DIGEST"))
    if impact["decision"] != CREDIT_AUDIT.impact_decision or impact["base"] != impact["head"] or any(
        not CREDIT_AUDIT.accepts(doc) for doc in impact["documents"]
    ):
        raise ValueError("invalid credit audit manifest")
    history, pending = persist_usage(run_dir, runner, draft_dir=draft_dir, spec=CREDIT_AUDIT)
    if journal_only:
        return
    docs = impact["documents"]
    _, outcomes = read_status(draft_dir / "status.json", {doc["doc_id"] for doc in docs}, False)
    docs = [doc for doc in docs if outcomes.get(doc["doc_id"]) == {"draft": "succeeded", "review": "succeeded"}]
    if not docs:
        return
    journal = history | pending if pending else journal_history(root, remote_journal_tip(root))
    branch = batch_branch(impact["batch_date"], spec=CREDIT_AUDIT)
    default = os.environ.get("HUB_DEFAULT_BRANCH", "main")
    repository = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO)
    if not vc.REPO_NAME_PATTERN.fullmatch(repository):
        raise ValueError("invalid Hub repository")
    if inspected := os.environ.get("HUB_INSPECT_SHA"):
        if any(runner.git("rev-parse", ref).stdout.strip() != inspected
               for ref in ("HEAD", f"refs/remotes/origin/{default}")):
            raise ValueError("Hub checkout or default branch differs from credit selection")
    files, records = audit_files(run_dir, draft_dir, root, impact, journal, docs)
    main_ref, prior, merged = checkout_batch(runner, branch, default, check_path=checked_credit_path)
    carry_audits(runner, branch, impact, journal, prior, files, records)
    stage_tree(runner, root, main_ref, prior, files, set())
    gates = runner.gates()
    title = f"docs: 근거 감사 {impact['batch_date']}"
    staged = runner.git("diff", "--cached", "--name-only", "-z").stdout
    if staged:
        for path in staged.rstrip("\0").split("\0"):
            checked_credit_path(path)
        runner.git(*BOT_CONFIG, "commit", "-m", title)
    comparison = runner.git("diff", "--quiet", main_ref, "HEAD", "--", check=False).returncode
    if comparison == 0:
        return
    if comparison != 1:
        raise ValueError("could not compare the credit batch against the default branch")
    active = active_pr(runner, repository, default, branch)
    if staged or merged:
        runner.git("push", "origin", f"HEAD:refs/heads/{branch}")
    update_pr(runner, repository, default, branch, title, pr_body(records, gates), active)
