"""Revalidate the untrusted draft artifact and prepare trusted publication output."""

from automation.collectors.bundle import vc
from automation.collectors.snapshot import dump_json
from automation.render import escape_text, render_model_sections
from automation.sync.artifacts import check_location
from automation.sync.draft import REASONS, artifact_names, read_optional, reusable
from automation.sync.evidence import Evidence, bundles_in, fresh_evidence, manifest_digest
from automation.sync.job import DOCS_SYNC
from automation.sync.journal import find_entry, job_id, local_entries, result_path
from automation.sync.model_output import validate_proposal, validate_review
from automation.sync.pages import DOCS, document_slug, render_sync_log, summary_proposal

LABELS = {
    "disabled": "외부 모델 호출 꺼짐",
    "anthropic_key_missing": "Anthropic 키 미설정",
    "openai_key_missing": "OpenAI 키 미설정",
    "no_publish": "발행 대상 변경 없음",
    "source_denied": "출처 정책에 따라 호출 차단",
    "source_unavailable": "근거 검증 실패 또는 원문 확인 불가",
    "input_too_large": "근거 입력 크기 제한 초과",
    "doc_limit": "배치별 문서 수 제한 초과",
    "budget_exceeded": "비용 한도 초과",
    "no_price": "가격 정보 미확인",
    "already_attempted": "이전 호출의 결과를 재사용할 수 없음",
    "reservation_unconfirmed": "원격 비용 예약을 확인할 수 없음",
    "provider_error": "제공자 오류 또는 응답 거절",
    "timeout": "제공자 응답 시간 초과",
    "validation_failed": "모델 응답 검증 실패 또는 응답 중단",
    "draft_unavailable": "사용 가능한 모델 초안 없음",
    "draft_failed": "모델 초안 작업 실패",
    "draft_skipped": "모델 초안 작업 미실행",
}


def pending_journal(draft_dir, impact, *, spec=DOCS_SYNC):
    path = draft_dir / "journal.jsonl"
    entries = local_entries(path)
    if not entries:
        return entries
    if impact["decision"] != spec.impact_decision:
        raise ValueError("unexpected journal for non-publish impact")
    seen = {
        job_id(impact, doc, stage, spec=spec): (doc["doc_id"], provider)
        for doc in impact["documents"] if spec.accepts(doc)
        for stage, provider in (("draft", "anthropic"), ("review", "openai"))
    }
    for key, entry in entries.items():
        if seen.get(key) != (entry["doc_id"], entry["provider"]) or (
            entry["batch_date"], entry["source_repository"], entry["source_revision"], entry.get("base_revision"),
            entry["job_kind"], entry.get("pr_numbers"),
        ) != (
            impact["batch_date"], impact["repository"], impact["head"], impact["base"],
            spec.job_kind, impact["pr_numbers"],
        ):
            raise ValueError("journal entry does not match inspected batch")
        if entry["cached_tokens"] + entry.get("cache_write_tokens", 0) > entry["input_tokens"]:
            raise ValueError("journal cache counts exceed total input")
    return entries


def journal_results(run_dir, draft_dir, root, impact, pending, *, spec=DOCS_SYNC):
    if not any(entry["outcome"] == "succeeded" for entry in pending.values()):
        return {}
    try:
        bundles = bundles_in(run_dir, impact)
        evidence = fresh_evidence(run_dir, root, impact, manifest_digest(impact))
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        # The money record must survive an invalid output or evidence artifact.
        return {}
    results = {}
    for doc in impact["documents"]:
        if not spec.accepts(doc):
            continue
        draft_entry = pending.get(job_id(impact, doc, "draft", spec=spec))
        review_entry = pending.get(job_id(impact, doc, "review", spec=spec))
        data = draft_dir / document_slug(doc["doc_id"])
        try:
            bundle = bundles[doc["doc_id"]]
            proposal = read_optional(data / "proposal.json")
            validate_proposal(proposal, bundle)
            _, sensitivity = evidence.checked_payload(doc, bundle, spec.payload)
            if reusable(draft_entry, proposal) and draft_entry["sensitivity"] == sensitivity:
                results[result_path(impact, doc, "draft", spec=spec)] = proposal
            if review_entry and review_entry["sensitivity"] == sensitivity:
                review = {
                    "verdicts": read_optional(data / "verdicts.json"),
                    "missing_evidence": read_optional(data / "missing-evidence.json"),
                }
                if reusable(review_entry, review):
                    validate_review(review["verdicts"], review["missing_evidence"], proposal, review_entry["model"])
                    results[result_path(impact, doc, "review", spec=spec)] = review
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            continue
    return results


def read_status(path, doc_ids, job_failed):
    value = read_optional(path)
    if value is None:
        return ("draft_failed" if job_failed else "draft_skipped"), {}
    if not isinstance(value, dict) or set(value) - {"state", "documents", "reason"}:
        raise ValueError("invalid draft status")
    state, documents = value.get("state"), value.get("documents")
    reason = value.get("reason")
    if not isinstance(documents, dict) or not set(documents) <= doc_ids or state not in {"skipped", "completed"}:
        raise ValueError("invalid draft status")
    if (state == "skipped" and reason not in REASONS) or (state == "completed" and reason is not None):
        raise ValueError("invalid draft status reason")
    for outcome in documents.values():
        if not isinstance(outcome, dict) or set(outcome) != {"draft", "review"} or any(
            not isinstance(item, str) or item not in REASONS | {"succeeded"} for item in outcome.values()
        ):
            raise ValueError("invalid document draft status")
        if outcome["review"] == "succeeded" and outcome["draft"] != "succeeded":
            raise ValueError("review cannot succeed without a proposal")
    return reason or "draft_unavailable", documents


def model_files(run_dir, draft_dir, root, impact, journal, files, *, job_failed=False):
    docs = [doc for doc in impact["documents"] if DOCS_SYNC.accepts(doc)]
    default_reason, outcomes = read_status(draft_dir / "status.json",
                                           {doc["doc_id"] for doc in docs}, job_failed)
    if not (run_dir / "proposals").exists():
        if any(outcome["draft"] == "succeeded" for outcome in outcomes.values()):
            raise ValueError("model output has no inspected proposal")
        # Earlier deterministic artifacts lack change summaries.
        return {}, []
    check_location(run_dir / "proposals", directory=True)
    bundles = bundles_in(run_dir, impact)
    evidence = Evidence(run_dir, root, impact)
    missing_items = []
    for doc in docs:
        doc_id = doc["doc_id"]
        bundle = bundles[doc_id]
        relative, deterministic, deterministic_bundle = summary_proposal(impact, doc, bundle)
        historical, historical_proposal, historical_bundle = summary_proposal(impact, doc, bundle, historical=True)
        if DOCS / historical in files:
            if DOCS / relative in files:
                raise ValueError("ambiguous change-summary pages")
            relative, deterministic, deterministic_bundle = historical, historical_proposal, historical_bundle
        page = DOCS / relative
        if page not in files:
            raise ValueError("inspected change-summary page missing")
        outcome = outcomes.get(doc_id, {})
        draft_state = outcome.get("draft", default_reason)
        if draft_state != "succeeded":
            sections = f"\n## 모델 초안\n- 작성 안 함 ({escape_text(LABELS[draft_state])})\n"
            files[page] = render_sync_log(impact, deterministic, deterministic_bundle, sections).encode()
            continue
        sensitivity = evidence.validate_bundle(doc, bundle)
        evidence.payload(doc, bundle)
        data = draft_dir / document_slug(doc_id)
        proposal = read_optional(data / "proposal.json")
        draft_entry = find_entry(journal, impact, doc, "draft")
        if not reusable(draft_entry, proposal) or draft_entry["sensitivity"] != sensitivity:
            raise ValueError("proposal does not match the usage journal")
        validate_proposal(proposal, bundle)

        review_model = None
        review = None
        verdicts, missing = [], []
        review_state = outcome["review"]
        if review_state == "succeeded":
            verdicts = read_optional(data / "verdicts.json")
            missing = read_optional(data / "missing-evidence.json")
            review = {"verdicts": verdicts, "missing_evidence": missing}
            review_entry = find_entry(journal, impact, doc, "review")
            if not reusable(review_entry, review) or review_entry["sensitivity"] != sensitivity:
                raise ValueError("verdicts do not match the usage journal")
            review_model = review_entry["model"]
            validate_review(verdicts, missing, proposal, review_model)
        missing_items.extend((doc_id, item) for item in missing)
        sections = render_model_sections(proposal, bundle, verdicts, missing, draft_entry["model"], review_model,
                                         LABELS.get(review_state))
        files[page] = render_sync_log(impact, deterministic, deterministic_bundle, sections).encode()
        proposal_path, review_path, receipt_path = artifact_names(impact, doc)
        files[proposal_path] = dump_json(proposal).encode()
        if review is not None:
            files[review_path] = dump_json(review).encode()
        files[receipt_path] = dump_json({"input_hash": impact["input_hash"]}).encode()
    return outcomes, missing_items
