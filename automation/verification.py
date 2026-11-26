"""Compare published claims and their pinned evidence without minting approval."""

import re
from datetime import date
from difflib import SequenceMatcher
from itertools import zip_longest

import yaml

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


def record_demotion(report, page, changes, *, claim_id=None):
    if report is not None:
        report.extend(
            {"page": str(page), "reason": reason, "citations": sorted(set(citations)),
             **({"claim_id": claim_id} if claim_id is not None else {})}
            for reason, citations in sorted(changes.items())
        )


def patches(text, edits):
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    return text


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


def set_page_fields(text, updates):
    opening = re.match(r"\A---(\r?\n)", text)
    if not opening:
        return text
    closing = re.compile(r"(?m)^---(?:\r?\n|$)").search(text, opening.end())
    if not closing:
        return text
    matter = text[opening.end():closing.start()]
    node = yaml.compose(matter, Loader=yaml.SafeLoader)
    if not isinstance(node, yaml.MappingNode):
        raise ValueError("expected frontmatter mapping")
    matter = update_frontmatter(matter, node, updates, opening[1])
    return text[:opening.end()] + matter + text[closing.start():]
