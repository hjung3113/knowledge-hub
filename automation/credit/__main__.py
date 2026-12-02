"""Plan a spare-credit evidence audit. Enabled runs and dry runs both only plan.
This command makes no provider calls or journal reservations.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from automation.credit.budget import CreditBudget, run_limits
from automation.credit.manifest import audit_manifest
from automation.credit.select import select_documents
from automation.published import published_tree
from automation.sync.artifacts import check_location, write_json
from automation.sync.hub_git import hub_git
from automation.sync.inputs import git
from automation.sync.inspect import inspect_batch
from automation.sync.journal import entries_from, journal_history, now, read_prices, remote_journal_tip

REPOSITORY = "hjung3113/analytics-platform"


def read_history(root, journal_file):
    if journal_file is not None:
        check_location(journal_file)
        return entries_from(journal_file.read_text(encoding="utf-8"), history_prices=read_prices(root))

    # The remote reader can fetch a missing commit. Keep any downloaded objects outside the Hub checkout.
    with tempfile.TemporaryDirectory(prefix="credit-journal-") as directory:
        scratch = Path(directory)
        origin = hub_git(root, "remote", "get-url", "origin").stdout.rstrip("\n")
        if ":" not in origin:
            origin = str(root / origin)
        hub_git(scratch, "init", "--bare")
        hub_git(scratch, "remote", "add", "origin", origin)
        pricing = Path("automation/policy/pricing.json")
        (scratch / pricing).parent.mkdir(parents=True)
        shutil.copyfile(root / pricing, scratch / pricing)
        return journal_history(scratch, remote_journal_tip(scratch))


def plan(root, platform, run_dir, journal_file):
    check_location(run_dir, allow_missing=True, directory=True)
    # Normalize lexically so `missing/..` is never created later, and use this path for every check and write.
    run_dir = Path(os.path.abspath(run_dir))
    check_location(run_dir, allow_missing=True, directory=True)
    resolved_run = run_dir.resolve()
    # Protect whole checkouts: git accepts a subdirectory and works on its enclosing top level.
    checkouts = [Path(git(checkout, "rev-parse", "--show-toplevel").strip()) for checkout in (root, platform)]
    # Compare directory identities so alternate casing on a case-insensitive volume is refused too.
    if any(parent.exists() and parent.samefile(checkout)
           for checkout in checkouts
           for parent in (resolved_run, *resolved_run.parents)):
        raise ValueError("run directory must be outside both checkouts")
    if run_dir.exists() and any(run_dir.iterdir()):
        raise ValueError("run directory must be new or empty")
    doc_limit, usd_limit = run_limits()
    today = now().date()
    head = git(platform, "rev-parse", "--verify", "HEAD^{commit}").strip()
    with published_tree(root) as (published, _):
        impact = inspect_batch(platform, REPOSITORY, head, root, published, run_dir / "inspection", today.isoformat(),
                               spec_root=published)
    history = read_history(root, journal_file)
    budget = CreditBudget(root, history)
    selected = select_documents(impact, history, doc_limit)
    costs = {provider: len(selected) * quote for provider, quote in budget.quotes.items()}
    reason = None
    if sum(costs.values()) > usd_limit:
        reason = "run_cap"
    elif selected and not budget.allows_run(costs, today):
        reason = "budget_exceeded"
    write_json(run_dir / "impact.json", audit_manifest(impact, selected, today.isoformat()))
    return {
        "selected": [doc["doc_id"] for doc in selected],
        "cost_usd": {provider: float(cost) for provider, cost in costs.items()},
        "allowed": reason is None,
        "reason": reason,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--platform-repo", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path, required=True,
                        help="New or empty directory outside both checkouts for inspection and audit")
    parser.add_argument("--journal-file", type=Path, help="Local JSONL usage journal for offline planning")
    parser.add_argument("--dry-run", action="store_true", help="Plan even if SPARE_CREDIT_ENABLED is not true")
    args = parser.parse_args(argv)
    if not args.dry_run and os.environ.get("SPARE_CREDIT_ENABLED") != "true":
        return 0
    try:
        summary = plan(args.hub_root.resolve(), args.platform_repo.resolve(), args.run_dir.absolute(),
                       args.journal_file.absolute() if args.journal_file is not None else None)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError, yaml.YAMLError):
        print("credit planning failed: check configuration, journal and inspection inputs", file=sys.stderr)
        return 2
    print(json.dumps(summary, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
