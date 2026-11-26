"""Compare published claims and their pinned evidence without minting approval."""

from datetime import date
from difflib import SequenceMatcher
from itertools import zip_longest

from automation.collectors._git import content_hash, split_lines_keepends


def bound_to_bundle(fields, bundle, feature):
    return bool(bundle and fields.get("feature_bundle") == feature
                and fields.get("source_repository") == bundle.get("repository")
                and fields.get("source_revision") == bundle.get("revision"))


def reviewed_status(fields, bundle, feature):
    """A reviewed page may omit its date. A verified page must have one."""
    if not bound_to_bundle(fields, bundle, feature) or fields.get("status") not in {"reviewed", "verified"}:
        return None
    if (value := fields.get("verified_at")) is None:
        return ("reviewed", None) if fields["status"] == "reviewed" else None
    try:
        if date.fromisoformat(value).isoformat() == value:
            return fields["status"], value
    except (TypeError, ValueError):
        pass
    return None


def excerpt_hash(data, start=None, end=None):
    if start is not None:
        lines = split_lines_keepends(data)
        end = start if end is None else end
        if not 1 <= start <= end <= len(lines):
            raise ValueError("Git citation is outside the blob")
        data = b"".join(lines[start - 1:end])
    return content_hash(data)


def claim_changes(prior_prose, candidate_prose, citations):
    """Citations pair a display locator with prior and candidate content identities."""
    changes = {}
    if prior_prose != candidate_prose:
        changes["published claim text changed"] = []
    for locator, before, after in citations:
        if before is None or after is None:
            changes.setdefault("citation could not be resolved", []).append(locator)
        elif before != after:
            changes.setdefault("cited evidence changed", []).append(locator)
    return changes


def compare_claims(prior_prose, candidate_prose, prior_evidence, candidate_evidence):
    old_values = [identity for _, identity in prior_evidence]
    new_values = [identity for _, identity in candidate_evidence]
    if old_values == new_values and None not in old_values:
        return claim_changes(prior_prose, candidate_prose, ())

    def pairs():
        # Align on content so one extra citation doesn't appear to change every one after it.
        alignment = SequenceMatcher(None, old_values, new_values, autojunk=False)
        for op, i, j, k, l in alignment.get_opcodes():
            for old, new in zip_longest(prior_evidence[i:j], candidate_evidence[k:l]):
                if op == "equal" and old[1] is not None:
                    continue
                label = " → ".join(dict.fromkeys(item[0] for item in (old, new) if item is not None))
                yield label, old[1] if old else "", new[1] if new else ""

    return claim_changes(prior_prose, candidate_prose, pairs())


def record_demotion(report, page, changes):
    if report is not None:
        report.extend(
            {"page": str(page), "reason": reason, "citations": sorted(set(citations))}
            for reason, citations in sorted(changes.items())
        )
