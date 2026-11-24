"""Validate and bind model outputs to their inspected document and proposal."""

from automation.collectors.bundle import vc
from automation.render import validate_shape, verdict_statuses


def validate_proposal(value, bundle):
    validate_shape(value, "doc_proposal")
    if (value["doc_id"], value["bundle_id"], value["source_revision"]) != (
        bundle["target_doc_id"], bundle["bundle_id"], bundle["revision"]
    ):
        raise ValueError("proposal coordinates do not match bundle")
    refs = {item["ref"] for item in bundle["sources"]}
    if any(not set(claim["source_refs"]) <= refs for section in value["sections"] for claim in section["claims"]):
        raise ValueError("proposal cites a ref outside its bundle")


def bind_review(result, proposal, model):
    identity = {key: proposal[key] for key in ("doc_id", "bundle_id", "source_revision")}
    verdicts = [
        dict({k: v for k, v in item.items() if v is not None}, **identity,
             proposal_hash=vc.proposal_hash(proposal), reviewer={"kind": "model", "id": model})
        for item in result["verdicts"]
    ]
    missing = result["missing_evidence"]
    validate_review(verdicts, missing, proposal, model)
    return {"verdicts": verdicts, "missing_evidence": missing}


def validate_review(verdicts, missing, proposal, model):
    if not isinstance(verdicts, list) or not isinstance(missing, list) or any(
        not isinstance(item, str) or not item.strip() for item in missing
    ):
        raise ValueError("invalid review lists")
    expected = {
        (section_index, claim_index)
        for section_index, section in enumerate(proposal["sections"])
        for claim_index in range(len(section["claims"]))
    }
    seen = set(verdict_statuses(proposal, verdicts))
    if any(item["reviewer"] != {"kind": "model", "id": model} or "approval" in item or "note" not in item
           for item in verdicts):
        raise ValueError("review must be bound to the answering model")
    if seen != expected or len(verdicts) != len(expected):
        raise ValueError("review must address each claim exactly once")
