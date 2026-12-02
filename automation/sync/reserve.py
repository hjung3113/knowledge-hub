"""Reserve both provider stages on the remote journal without model keys."""

import argparse
import os
from decimal import Decimal, InvalidOperation
from pathlib import Path
import subprocess
import sys

from automation.providers import Result
from automation.sync.draft import PROVIDERS, call_estimate, limits, trusted_manifest
from automation.sync.evidence import Evidence, bundles_in, canonical_json, read_impact
from automation.sync.job import DOCS_SYNC
from automation.sync.journal import (
    Budget, amount, find_entry, journal_entry, journal_history, now, remote_journal_tip, reservation_owner,
)
from automation.sync.publish import Runner
from automation.sync.publish_journal import append_to_branch


def reserve(run_dir, root, *, review_key_present, platform=None, runner=None, spec=DOCS_SYNC):
    if not spec.enabled("reserve"):
        return
    review_key_present = review_key_present and spec.enabled("reserve_review")
    impact = read_impact(run_dir)
    expected = trusted_manifest(root, impact, platform)
    owner = reservation_owner()
    if not owner:
        raise ValueError("reservation requires a unique run and attempt")
    if impact["decision"] != spec.impact_decision:
        return
    bundles = bundles_in(run_dir, impact)
    evidence = Evidence(run_dir, root, impact)
    limit, max_bytes = limits(spec=spec)
    parent = remote_journal_tip(root)
    history = journal_history(root, parent)
    budget = Budget(root, history)
    recorded_at = now()
    pending = {}
    cap = spec.run_usd_cap() if spec.run_usd_cap else None
    reserved = Decimal(0)
    if cap is not None:
        # Re-running the reserve step must account for reservations it already made.
        reserved += sum(amount(entry["estimated_usd"]) for entry in history.values()
                        if entry["job_kind"] == spec.job_kind and entry.get("reservation_owner") == owner)
    remaining = dict.fromkeys(PROVIDERS, limit)
    for doc in impact["documents"]:
        if not spec.accepts(doc):
            continue
        bundle = bundles[doc["doc_id"]]
        try:
            payload, sensitivity = evidence.checked_payload(doc, bundle, spec.payload)
            data = canonical_json(payload)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if len(data.encode("utf-8")) > max_bytes:
            continue
        prior = find_entry(history, impact, doc, "draft", spec=spec)
        draft_available = prior is not None and prior["outcome"] == "succeeded"
        for stage, (provider, _, _) in PROVIDERS.items():
            if stage == "review" and not (review_key_present and draft_available):
                continue
            if not remaining[stage] or find_entry(history, impact, doc, stage, spec=spec) is not None:
                continue
            model, _, cost = call_estimate(root, budget, stage, data, review_upper_bound=stage == "review", spec=spec)
            if cost is None or not spec.budget_allows(budget, provider, cost, recorded_at.date()):
                continue
            if cap is not None and reserved + cost > cap:
                break
            entry = journal_entry(impact, doc, provider, Result(model), sensitivity, cost, None, spec=spec)
            entry.update(outcome="reserved", reservation_owner=owner, inspection_digest=expected,
                         recorded_at=recorded_at.isoformat())
            pending[entry["job_id"]] = history[entry["job_id"]] = entry
            if cap is not None:
                reserved += cost
            remaining[stage] -= 1
            if stage == "draft":
                draft_available = True
        else:
            continue
        break
    append_to_branch(runner or Runner(root), pending, {}, parent=parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--platform-repo", type=Path, help="Pinned platform checkout for direct runs")
    args = parser.parse_args()
    if os.environ.get("EXTERNAL_LLM_ENABLED") != "true" or os.environ.get("SYNC_ANTHROPIC_KEY_PRESENT") != "true":
        return 0
    try:
        reserve(args.run_dir.absolute(), args.hub_root.resolve(),
                review_key_present=os.environ.get("SYNC_OPENAI_KEY_PRESENT") == "true", platform=args.platform_repo)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, InvalidOperation, subprocess.SubprocessError):
        print("reserve failed: could not validate or push remote usage reservations", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
