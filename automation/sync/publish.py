"""Validate a sync artifact and update its rolling documentation pull request."""

import argparse
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import quote

from automation.collectors._git import SHA_RE
from automation.collectors.bundle import load_policy, vc
from automation.render import escape_text, one_line
from automation.sync.artifacts import (
    database_input_changes,
    ATLAS, JOURNAL_RESULTS, check_location, checked_relative, managed_directory, validate_impact,
)
from automation.sync.draft import MESSAGES
from automation.sync.evidence import manifest_digest, read_impact, verify_manifest
from automation.sync.hub_git import hub_git
from automation.sync.inputs import git as platform_git
from automation.sync.job import DOCS_SYNC
from automation.sync.journal import amount, branch_entries, journal_history, read_prices, remote_journal_tip, settles
from automation.sync.publish_journal import append_to_branch
from automation.sync.publish_models import journal_results, model_files, pending_journal


BOT = "github-actions[bot]"
BOT_EMAIL = f"41898282+{BOT}@users.noreply.github.com"
BOT_CONFIG = ("-c", f"user.name={BOT}", "-c", f"user.email={BOT_EMAIL}", "-c", "commit.gpgsign=false")
DEFAULT_REPO = "hjung3113/knowledge-hub"
PLATFORM_MAIN = "refs/remotes/origin/main"
GATE_RUN_PREFIXES = ("SYNC_", "HUB_", "DOCS_SYNC_")
GATE_RUN_KEYS = {"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GITHUB_STEP_SUMMARY", "KH_PROVIDER_RECORD_DIR",
                 "RUN_DIR", "DRAFT_DIR", "PLATFORM_DIR"}
TREE_GATES = (
    ("Contracts", (sys.executable, "scripts/validate_contracts.py"), "."),
    ("Docs", (sys.executable, "scripts/validate_docs.py"), "."),
)
GATES = (
    *TREE_GATES,
    ("Workflow policy", (sys.executable, "scripts/check_workflows.py"), "."),
    ("Unit tests", (sys.executable, "-m", "unittest", "discover", "-s", "tests"), "."),
    ("MDX", ("npm", "run", "check:mdx"), "apps/docs"),
    ("Build", ("npm", "run", "build"), "apps/docs"),
)


class Runner:
    """The subprocess boundary for Git, GitHub and the publication gates."""

    def __init__(self, root):
        self.root = root

    def git(self, *args, check=True):
        return hub_git(self.root, *args, check=check)

    def gh(self, *args, check=True):
        return self._call("gh", *args, check=check, env=os.environ.copy())

    def _call(self, *args, check, env=None):
        return subprocess.run(args, cwd=self.root, check=check, capture_output=True, text=True, env=env)

    @staticmethod
    def without_tokens():
        return {key: value for key, value in os.environ.items() if key not in {"GH_TOKEN", "GITHUB_TOKEN"}}

    @staticmethod
    def gate_env():
        # Gates check the proposed tree, not this run: the unit tests build their own
        # runs, so this run's inputs (inspect digest, Hub SHA, draft result) and
        # provider keys must not reach them.
        env = {key: value for key, value in Runner.without_tokens().items()
               if not key.startswith(GATE_RUN_PREFIXES) and key not in GATE_RUN_KEYS}
        env.update(NEXT_TELEMETRY_DISABLED="1")
        return env

    def gates(self):
        env = self.gate_env()
        for name, command, directory in GATES:
            print(f"Running gate: {name}", flush=True)
            subprocess.run(command, cwd=self.root / directory, env=env, check=True)
        return [name for name, _, _ in GATES]


def artifact_files(run_dir):
    check_location(run_dir, directory=True)
    for directory, dirs, names in os.walk(run_dir, followlinks=False):
        for name in dirs:
            check_location(Path(directory) / name, directory=True)
        for name in names:
            check_location(Path(directory) / name)
    check_location(run_dir / "impact.json")
    impact = vc.read_json(run_dir / "impact.json")
    validate_impact(impact)
    tree = run_dir / "tree"
    if impact["decision"] != "publish":
        if tree.exists() or tree.is_symlink():
            raise ValueError("non-publish impact contains a proposed tree")
        return impact, {}, set()
    check_location(tree, directory=True)
    files = {}
    for directory, dirs, names in os.walk(tree, followlinks=False):
        for name in sorted(dirs):
            relative = (Path(directory) / name).relative_to(tree)
            if relative == JOURNAL_RESULTS.parent or not managed_directory(relative):
                raise ValueError(f"unmanaged artifact path: {relative.as_posix()!r}")
        for name in sorted(names):
            path = Path(directory) / name
            check_location(path)
            relative = checked_relative(path.relative_to(tree).as_posix())
            if relative.parts[:2] == ("atlas", "proposals"):
                raise ValueError("model proposals are admitted only from validated draft JSON")
            data = path.read_bytes()
            if relative.suffix == ".json":
                vc.parse_json(data.decode("utf-8"))
            else:
                data.decode("utf-8")
            files[relative] = data
    removals = {checked_relative(path) for path in impact["remove_paths"]}
    if any(path.parts[:2] != ("atlas", "snapshots") for path in removals):
        raise ValueError("only snapshots can be removed by an impact artifact")
    if not files or removals.intersection(files):
        raise ValueError("artifact has an empty or conflicting proposed tree")
    return impact, files, removals


def batch_branch(batch, *, spec=DOCS_SYNC):
    if date.fromisoformat(batch).isoformat() != batch:
        raise ValueError("batch date must use YYYY-MM-DD")
    return spec.branch_format.format(date=batch)


def checkout_batch(runner, branch, default, *, check_path=checked_relative):
    current = runner.git("symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    if current.returncode not in {0, 1}:
        raise ValueError("could not determine current branch")
    if current.returncode == 0 and current.stdout.strip() != branch:
        raise ValueError(f"refusing current branch {current.stdout.strip()!r}; use detached HEAD or {branch}")
    if branch == default:
        raise ValueError("refusing to publish on the default branch")
    if runner.git("status", "--porcelain", "--untracked-files=no").stdout:
        raise ValueError("publish requires a clean tracked checkout")
    main_ref = f"refs/remotes/origin/{default}"
    day_ref = f"refs/remotes/origin/{branch}"
    exists = runner.git("show-ref", "--verify", "--quiet", day_ref, check=False)
    if exists.returncode not in {0, 1}:
        raise ValueError("could not resolve the remote batch branch")
    start = day_ref if exists.returncode == 0 else main_ref
    # Check what the batch branch contains before switching to it.
    merge_base = runner.git("merge-base", main_ref, start).stdout.strip()
    prior = {
        check_path(path) for path in runner.git(
            "diff", "--no-renames", "--name-only", "-z", merge_base, start, "--"
        ).stdout.split("\0") if path
    }
    local = runner.git("show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False)
    if local.returncode == 0 and runner.git("rev-parse", branch).stdout != runner.git("rev-parse", start).stdout:
        raise ValueError("local batch branch differs from its remote starting point")
    runner.git("switch", "-C", branch, start)
    if runner.git("symbolic-ref", "--short", "HEAD").stdout.strip() != branch:
        raise ValueError("refusing to apply files outside the batch branch")
    main_sha = runner.git("rev-parse", main_ref).stdout.strip()
    merged = merge_base != main_sha
    if merged:
        # This branch contains only managed output. Start the merge with the
        # exact default tree, then apply the fresh projection computed from it.
        merge = runner.git(*BOT_CONFIG, "commit-tree", f"{main_sha}^{{tree}}", "-p", "HEAD", "-p", main_sha,
                           "-m", f"Merge {default} into {branch}").stdout.strip()
        runner.git("reset", "--keep", merge)
    return main_ref, prior, merged


def stage_tree(runner, root, main_ref, prior, files, removals):
    # Apply a fresh projection of the current artifact. Undo paths from the previous
    # same-day projection when they no longer occur in the new artifact.
    for relative in sorted((prior | set(files) | removals)):
        check_location(root / relative, allow_missing=True)
    for relative in sorted(prior - files.keys() - removals):
        path = relative.as_posix()
        baseline = runner.git("ls-tree", "--full-tree", main_ref, "--", path).stdout
        if baseline:
            if not baseline.startswith(("100644 blob ", "100755 blob ")):
                raise ValueError(f"baseline path is not a regular file: {path}")
            runner.git("restore", f"--source={main_ref}", "--staged", "--worktree", "--", path)
        elif runner.git("ls-files", "--", path).stdout:
            runner.git("rm", "--", path)
    for relative in sorted(removals):
        if runner.git("ls-files", "--", relative.as_posix()).stdout:
            runner.git("rm", "--", relative.as_posix())
    for relative, data in sorted(files.items()):
        write_projected_file(root / relative, data)
        runner.git("add", "--", relative.as_posix())


def write_projected_file(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    # Replacing the directory entry also avoids writing through a hard link.
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".sync-", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            temporary.chmod(0o644)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def bounded_lines(entries, total, limit, label, artifact="impact.json"):
    lines = []
    for line in entries:
        limit -= len(line.encode("utf-8")) + 1
        if limit < 0:
            break
        lines.append(line)
    if omitted := total - len(lines):
        lines.append(f"- … and {omitted} more {label}. See `{artifact}` in the run artifact.")
    return lines


def changed_source_lines(documents):
    for doc in documents:
        for source in doc["sources"]:
            if source["classification"] == "changed":
                locator = one_line(source["new"]["locator"])
                # Use a delimiter longer than any run in the untrusted locator.
                ticks = "`" * (1 + max(map(len, re.findall(r"`+", locator)), default=0))
                yield f"- `{source['ref']}` in `{doc['doc_id']}` changed → {ticks} {locator} {ticks}"


def pr_body(impact, gates, journal=(), outcomes=None, missing=()):
    repository = impact["repository"]
    url = f"https://github.com/{repository}"
    base, head = impact["base"], impact["head"]
    prs = impact["pr_numbers"]
    documents = impact["documents"]
    changed = sum(source["classification"] == "changed" for doc in documents for source in doc["sources"])
    usage_lines = []
    usage = {}
    for entry in journal:
        totals = usage.setdefault(entry["provider"], [0, 0, 0, 0])
        totals[0] += entry["input_tokens"]
        totals[1] += entry["output_tokens"]
        totals[2] += entry["cached_tokens"]
        totals[3] += amount(entry["estimated_usd"])
    if not usage:
        usage_lines.append("- Model usage: no model call")
    for provider, (input_tokens, output_tokens, cached, usd) in sorted(usage.items()):
        usage_lines.append(f"- {escape_text(provider)} usage: {input_tokens} input ({cached} cache reads), "
                     f"{output_tokens} output, estimated USD {usd:.8f}")
    lines = [
        f"## Docs sync · {impact['batch_date']}",
        "",
        f"- Base [{base[:7]}]({url}/commit/{base})",
        f"- Head [{head[:7]}]({url}/commit/{head})",
        *usage_lines,
        "",
        "### Merged PRs in range",
        *(bounded_lines((f"- [#{pr}]({url}/pull/{pr})" for pr in prs), len(prs), 6_000, "merged PRs")
          if prs else ["- None parsed"]),
        "",
        "### Document impact",
        *bounded_lines((f"- `{doc['doc_id']}` — **{doc['decision']}**" for doc in documents),
                       len(documents), 4_000, "documents"),
    ]
    if inputs := database_input_changes(impact):
        lines.append(f"- Database reference regenerated for {len(inputs)} changed input paths. See `impact.json`.")
    if changed:
        lines.extend(["", "### Changed sources",
                      *bounded_lines(changed_source_lines(documents), changed, 14_000, "changed sources")])
    if outcomes:
        lines.extend(["", "### Model drafting and review"])
        details = (
            (doc_id, ", ".join(f"{stage}: {MESSAGES.get(result, result)}" for stage, result in outcome.items()))
            for doc_id, outcome in sorted(outcomes.items())
        )
        lines.extend(bounded_lines((f"- `{doc_id}` — {escape_text(detail)}" for doc_id, detail in details),
                                   len(outcomes), 4_000, "model outcomes", "draft/status.json"))
    if missing:
        lines.extend(["", "### Missing evidence"])
        lines.extend(bounded_lines((f"- `{doc_id}` — {escape_text(item)}" for doc_id, item in missing),
                                   len(missing), 8_000, "missing evidence items", "draft"))
    lines.extend([
        "", "### Reviewer checks",
        "- Review the new source ranges, draft page claims and any catalog items marked unknown.",
        "- Reconcile curated prose with the change summary and approve the docs PR before merge.",
    ])
    if impact["storybook"]["carried_forward"]:
        observed = impact["storybook"]["observed_revision"]
        lines.append(f"- Storybook deployment observed at `{observed}`. Story IDs were not re-verified at head.")
    if gates:
        lines.extend(["", "### Gates", *(f"- {gate}: passed" for gate in gates)])
    lines.append("")
    return "\n".join(lines)


def write_summary_line(line):
    print(line)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as file:
            file.write(f"\n{line}\n")


def snapshot_revision(raw, repository):
    snapshot = vc.parse_json(raw)["snapshot"]
    revision = snapshot["revision"]
    if (snapshot["kind"] != "git_tree" or vc.repository_key(snapshot["repository"]) != vc.repository_key(repository)
            or not SHA_RE.fullmatch(revision)):
        raise ValueError("invalid proposal platform repository or revision")
    return revision.lower()


def is_ancestor(platform, older, newer):
    result = platform_git(platform, "merge-base", "--is-ancestor", older, newer, check=False)
    if result not in {0, 1}:
        raise ValueError(f"could not compare platform revisions {older} and {newer}")
    return result == 0


def on_platform_main(platform, revision):
    return (platform_git(platform, "cat-file", "-t", revision).strip() == "commit"
            and is_ancestor(platform, revision, PLATFORM_MAIN))


def open_proposals(runner, repository, default, platform, impact, snapshot_path, *, spec=DOCS_SYNC):
    if not on_platform_main(platform, impact["head"]):
        raise ValueError("inspection head is not on fetched platform main")
    result = runner.gh("pr", "list", "--repo", repository, "--state", "open", "--limit", "1000",
                       "--base", default, "--json", "number,url,headRefName,headRefOid,baseRefName,isCrossRepository")
    proposals = []
    prs = vc.parse_json(result.stdout)
    if len(prs) >= 1000:
        raise ValueError("cannot reconcile a truncated open PR list")
    for pr in prs:
        name = pr["headRefName"]
        if pr["isCrossRepository"] or pr["baseRefName"] != default or not spec.matches_branch(name, flags=re.ASCII):
            continue
        oid = pr["headRefOid"]
        local = runner.git("rev-parse", "--verify", f"refs/remotes/origin/{name}", check=False)
        if not SHA_RE.fullmatch(oid) or local.returncode or local.stdout.strip() != oid:
            raise ValueError(f"PR #{pr['number']} head differs from fetched Hub branch; run the batch again")
        recorded = runner.git("show", f"{oid}:{snapshot_path}").stdout
        revision = snapshot_revision(recorded, impact["repository"])
        if not on_platform_main(platform, revision):
            raise ValueError(f"PR #{pr['number']} revision is not on fetched platform main")
        proposals.append((pr, revision))
    return proposals


def update_pr(runner, repository, default, branch, title, body, active):
    if active:
        runner.gh("pr", "edit", str(active["number"]), "--repo", repository, "--title", title, "--body", body)
        url = active["url"]
    else:
        result = runner.gh("pr", "create", "--repo", repository, "--head", branch, "--base", default,
                           "--title", title, "--body", body, check=False)
        if result.returncode:
            if "github actions is not permitted to create or approve pull requests" not in result.stderr.lower():
                raise ValueError(f"PR creation failed: {one_line(result.stderr).strip()}")
            compare = f"https://github.com/{repository}/compare/{default}...{branch}?expand=1"
            write_summary_line(f"GitHub Actions cannot create pull requests here. Open {compare}")
            return
        url = result.stdout.strip()
    return url


def persist_usage(run_dir, runner, *, draft_dir=None, spec=DOCS_SYNC):
    if not spec.enabled("settle"):
        return {}, {}
    impact = read_impact(run_dir)
    digest = manifest_digest(impact)
    if (expected := os.environ.get("SYNC_INSPECT_DIGEST")) is not None:
        verify_manifest(impact, expected)
    draft_dir = draft_dir if draft_dir is not None else run_dir / spec.draft_directory
    pending = pending_journal(draft_dir, impact, spec=spec)
    if not pending:
        return {}, pending
    parent = remote_journal_tip(runner.root)
    history = journal_history(runner.root, parent)
    prices = read_prices(runner.root)
    for key, entry in pending.items():
        prior = history.get(key)
        if not prior or not prior.get("reservation_owner") or prior.get("inspection_digest") != digest or (
            entry != prior and not settles(prior, entry, prices)
        ):
            raise ValueError("journal entry does not match a durable reservation for the inspected batch")
    results = journal_results(run_dir, draft_dir, runner.root, impact, pending, spec=spec)
    append_to_branch(runner, pending, results, parent=parent)
    return history, pending


def nonpublish_reason(impact):
    if impact["decision"] == "skip":
        return "Cited evidence is unchanged from the committed base."
    sources = [
        f"{doc['doc_id']}/{source['ref']}: {source.get('hold_reason', 'cited evidence is missing')}"
        for doc in impact["documents"] for source in doc["sources"] if source["classification"] == "missing"
    ]
    return "\n".join(bounded_lines((one_line(source) for source in sources), len(sources), 8_000, "missing sources"))


def close_superseded(runner, repository, proposals, impact, reason, *, default, inspected_hub):
    for pr, revision in proposals:
        if not inspected_hub:
            raise ValueError("HUB_INSPECT_SHA is required to close a proposal")
        head = runner.gh("api", f"repos/{repository}/git/ref/heads/{quote(default, safe='')}",
                         "--jq", ".object.sha").stdout.strip()
        if head != inspected_hub:
            raise ValueError("Hub default branch advanced after inspection; run the batch again")
        runner.gh("pr", "close", str(pr["number"]), "--repo", repository, "--comment",
                  f"Superseded by `{impact['decision']}` at platform SHA `{impact['head']}` "
                  f"(proposal SHA `{revision}`).\n\n{reason}")


def publish(run_dir, root, *, draft_dir=None, platform=None, dry_run=False, runner=None):
    run_dir = run_dir.absolute()
    root = root.resolve()
    runner = runner or Runner(root)
    draft_dir = draft_dir.absolute() if draft_dir is not None else run_dir / "draft"
    # Read and persist the handoff once before reconciliation or publication gates.
    if dry_run:
        history, journal = {}, pending_journal(draft_dir, read_impact(run_dir))
    else:
        history, journal = persist_usage(run_dir, runner, draft_dir=draft_dir)
    impact, files, removals = artifact_files(run_dir)
    outcomes, missing = {}, []
    if impact["decision"] == "publish":
        if not history:
            history = {key: entry for _, entries in branch_entries(root).values() for key, entry in entries.items()}
        outcomes, missing = model_files(run_dir, draft_dir, root, impact, history | journal, files,
                                        job_failed=os.environ.get("HUB_DRAFT_RESULT") in {"failure", "cancelled"})
    if dry_run:
        print("\n".join([f"Dry run: {impact['decision']}", *(f"Update {path}" for path in sorted(files)),
                         *(f"Remove {path}" for path in sorted(removals)),
                         "\n" + pr_body(impact, (), journal.values(), outcomes, missing)]))
        return
    if platform is None:
        raise ValueError("a local platform commit graph is required for reconciliation")
    _, allowlist = load_policy(root / "automation/policy/sources.json")
    if vc.repository_key(impact["repository"]) not in allowlist:
        raise ValueError("impact repository is not on the source allowlist")
    batch = impact["batch_date"]
    branch = batch_branch(batch)
    default = os.environ.get("HUB_DEFAULT_BRANCH", "main")
    repository = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", repository):
        raise ValueError("invalid Hub repository")
    inspected_hub = os.environ.get("HUB_INSPECT_SHA")
    if inspected_hub and runner.git("rev-parse", f"refs/remotes/origin/{default}").stdout.strip() != inspected_hub:
        raise ValueError("Hub default branch advanced after inspection; run the batch again")
    snapshot_path = ATLAS / "snapshots" / impact["repository"].split("/")[1] / "git-tree.json"
    if impact["decision"] == "publish" and (
        snapshot_path not in files or snapshot_revision(files[snapshot_path].decode("utf-8"), impact["repository"]) != impact["head"]
    ):
        raise ValueError("proposed snapshot does not record the inspection head")
    proposals = open_proposals(runner, repository, default, platform, impact, snapshot_path)
    for pr, revision in proposals:
        if revision != impact["head"] and is_ancestor(platform, impact["head"], revision):
            write_summary_line(f"Inspection SHA {impact['head']} is older than open PR #{pr['number']} "
                               f"at {revision}. Kept the newer proposal.")
            return
    superseded = [(pr, revision) for pr, revision in proposals
                  if revision != impact["head"] and is_ancestor(platform, revision, impact["head"])]
    same_revision = [(pr, revision) for pr, revision in proposals if revision == impact["head"]]
    if impact["decision"] != "publish":
        close_superseded(runner, repository, superseded + same_revision, impact, nonpublish_reason(impact),
                         default=default, inspected_hub=inspected_hub)
        return
    active = next(((pr, revision) for pr, revision in proposals if pr["headRefName"] == branch), None)
    if active and active[1] != impact["head"] and active not in superseded:
        raise ValueError("cannot replace a proposal at a diverging platform revision")
    main_ref, prior, merged = checkout_batch(runner, branch, default)
    stage_tree(runner, root, main_ref, prior, files, removals)
    gates = runner.gates()
    diff = runner.git("diff", "--cached", "--stat").stdout
    if not diff:
        print("Batch branch already matches the proposed tree.")
    body = pr_body(impact, gates, journal.values(), outcomes, missing)
    title = f"docs: sync {batch}"
    if diff:
        runner.git(*BOT_CONFIG, "commit", "-m", title)
    comparison = runner.git("diff", "--quiet", main_ref, "HEAD", "--", check=False)
    if comparison.returncode == 0:
        close_superseded(runner, repository, superseded + same_revision, impact,
                         "The projected tree matches the Hub default branch.",
                         default=default, inspected_hub=inspected_hub)
        return
    if comparison.returncode != 1:
        raise ValueError("could not compare the batch tree against the default branch")
    if diff or merged:
        runner.git("push", "origin", f"HEAD:refs/heads/{branch}")
    if url := update_pr(runner, repository, default, branch, title, body, active[0] if active else None):
        replaced = [(pr, revision) for pr, revision in proposals if pr["headRefName"] != branch and (
            (pr, revision) in superseded or revision == impact["head"] and pr["headRefName"] < branch
        )]
        close_superseded(runner, repository, replaced, impact, f"Replacement proposal: {url}.",
                         default=default, inspected_hub=inspected_hub)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--draft-dir", type=Path, help="Directory containing the separate draft handoff")
    parser.add_argument("--platform-repo", type=Path, help="Local platform commit graph required for reconciliation")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--journal-only", action="store_true")
    args = parser.parse_args()
    try:
        if args.journal_only:
            persist_usage(args.run_dir.absolute(), Runner(args.hub_root.resolve()), draft_dir=args.draft_dir)
        else:
            publish(args.run_dir, args.hub_root, draft_dir=args.draft_dir,
                    platform=args.platform_repo, dry_run=args.dry_run)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        print(f"publish failed: {one_line(detail).strip()}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
