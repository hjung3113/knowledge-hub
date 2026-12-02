"""Plan, reserve, draft or publish a pinned spare-credit evidence audit."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import InvalidOperation
from pathlib import Path

import yaml

from automation.credit.audit import CREDIT_AUDIT, prepare_inputs
from automation.credit.budget import CreditBudget, run_limits
from automation.credit.publish import publish
from automation.published import published_tree
from automation.sync.artifacts import check_location
from automation.sync.draft import draft
from automation.sync.evidence import manifest_digest
from automation.sync.hub_git import hub_git
from automation.sync.inputs import git
from automation.sync.inspect import inspect_batch
from automation.sync.journal import entries_from, journal_history, now, read_prices, remote_journal_tip
from automation.sync.reserve import reserve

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
    recorded_at = now()
    today = recorded_at.date()
    head = git(platform, "rev-parse", "--verify", "HEAD^{commit}").strip()
    history = read_history(root, journal_file)
    budget = CreditBudget(root, history)
    summary = {}

    def prepare(impact, specs, base_dir, snapshots, blobs):
        manifest, costs = prepare_inputs(root, run_dir, impact, specs, base_dir, snapshots, blobs,
                                         history, recorded_at, doc_limit)
        selected = [doc["doc_id"] for doc in manifest["documents"]]
        reason = None
        if sum(costs.values()) > usd_limit:
            reason = "run_cap"
        elif selected and not budget.allows_run(costs, today):
            reason = "budget_exceeded"
        summary.update(selected=selected, cost_usd={provider: float(cost) for provider, cost in costs.items()},
                       allowed=reason is None, reason=reason, manifest_digest=manifest_digest(manifest))

    with published_tree(root) as (published, _):
        inspect_batch(platform, REPOSITORY, head, root, published, run_dir / "inspection", today.isoformat(),
                      spec_root=published, on_inspected=prepare)
    return summary


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    # The first planning interface accepted options without a subcommand.
    if argv and argv[0].split("=")[0] in {"--hub-root", "--run-dir", "--platform-repo", "--journal-file", "--dry-run"}:
        argv = ["plan", *argv]
    parser = argparse.ArgumentParser(description=__doc__)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--hub-root", type=Path, required=True)
    shared.add_argument("--run-dir", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    planning = commands.add_parser("plan", parents=[shared], help="Inspect and quote the selected audit inputs")
    planning.add_argument("--platform-repo", type=Path, required=True)
    planning.add_argument("--journal-file", type=Path, help="Local JSONL usage journal for offline planning")
    planning.add_argument("--dry-run", action="store_true", help="Plan even if SPARE_CREDIT_ENABLED is not true")
    commands.add_parser("reserve", parents=[shared], help="Reserve against the journal using key-presence flags")
    commands.add_parser("draft", parents=[shared], help="Draft and review using confirmed reservations")
    publishing = commands.add_parser("publish", parents=[shared], help="Settle usage and propose reviewed audit records")
    publishing.add_argument("--draft-dir", type=Path, help="Downloaded draft artifact directory")
    publishing.add_argument("--journal-only", action="store_true", help="Persist usage before publication setup")
    args = parser.parse_args(argv)
    command = args.command
    if command == "plan":
        if not args.dry_run and os.environ.get("SPARE_CREDIT_ENABLED") != "true":
            return 0
    elif not CREDIT_AUDIT.enabled(command):
        return 0

    try:
        root, run_dir = args.hub_root.resolve(), args.run_dir.absolute()
        if command == "plan":
            journal_file = args.journal_file.absolute() if args.journal_file is not None else None
            summary = plan(root, args.platform_repo.resolve(), run_dir, journal_file)
            print(json.dumps(summary, allow_nan=False))
        elif command == "reserve":
            reserve(run_dir, root, review_key_present=CREDIT_AUDIT.enabled("reserve_review"),
                    spec=CREDIT_AUDIT)
        elif command == "draft":
            result = draft(run_dir, root, spec=CREDIT_AUDIT)
            print(f"credit draft: {result['state']}")
        else:
            publish(run_dir, root, draft_dir=args.draft_dir, journal_only=args.journal_only)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, InvalidOperation, subprocess.SubprocessError,
            yaml.YAMLError):
        print(f"credit {command} failed: check configuration, journal and audit inputs", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
