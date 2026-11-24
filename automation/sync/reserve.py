"""Reserve both provider stages on the remote journal without model keys."""

import argparse
import os
from decimal import InvalidOperation
from pathlib import Path
import subprocess
import sys

from automation.providers import Result
from automation.sync.draft import PROVIDERS, call_estimate, limits, trusted_manifest
from automation.sync.evidence import Evidence, bundles_in, canonical_json, read_impact
from automation.sync.journal import (
    Budget, find_entry, journal_entry, journal_history, now, remote_journal_tip, reservation_owner,
)
from automation.sync.publish import Runner
from automation.sync.publish_journal import append_to_branch


def reserve(run_dir, root, *, review_key_present, platform=None, runner=None):
    impact = read_impact(run_dir)
    expected = trusted_manifest(root, impact, platform)
    owner = reservation_owner()
    if not owner:
        raise ValueError("reservation requires a unique run and attempt")
    if impact["decision"] != "publish":
        return
    bundles = bundles_in(run_dir, impact)
    evidence = Evidence(run_dir, root, impact)
    limit, max_bytes = limits()
    parent = remote_journal_tip(root)
    history = journal_history(root, parent)
    budget = Budget(root, history)
    recorded_at = now()
    pending = {}
    remaining = dict.fromkeys(PROVIDERS, limit)
    for doc in impact["documents"]:
        if doc["decision"] != "review":
            continue
        bundle = bundles[doc["doc_id"]]
        try:
            sensitivity = evidence.validate_bundle(doc, bundle)
            data = canonical_json(evidence.payload(doc, bundle))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if len(data.encode("utf-8")) > max_bytes:
            continue
        prior = find_entry(history, impact, doc, "draft")
        draft_available = prior is not None and prior["outcome"] == "succeeded"
        for stage, (provider, _, _) in PROVIDERS.items():
            if stage == "review" and not (review_key_present and draft_available):
                continue
            if not remaining[stage] or find_entry(history, impact, doc, stage) is not None:
                continue
            model, _, cost = call_estimate(root, budget, stage, data, review_upper_bound=stage == "review")
            if cost is None or not budget.allows(provider, cost, recorded_at.date()):
                continue
            entry = journal_entry(impact, doc, provider, Result(model), sensitivity, cost, None)
            entry.update(outcome="reserved", reservation_owner=owner, inspection_digest=expected,
                         recorded_at=recorded_at.isoformat())
            pending[entry["job_id"]] = history[entry["job_id"]] = entry
            remaining[stage] -= 1
            if stage == "draft":
                draft_available = True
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
