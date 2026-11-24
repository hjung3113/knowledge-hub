"""Validate a sync artifact and update its rolling documentation pull request."""

import argparse
import base64
import os
import re
import stat
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from automation.collectors.bundle import load_policy, vc
from automation.render import one_line
from automation.sync.artifacts import checked_relative, managed_directory, validate_impact


BOT = "github-actions[bot]"
BOT_EMAIL = f"41898282+{BOT}@users.noreply.github.com"
BOT_CONFIG = ("-c", f"user.name={BOT}", "-c", f"user.email={BOT_EMAIL}", "-c", "commit.gpgsign=false")
DEFAULT_REPO = "hjung3113/knowledge-hub"
GATES = (
    ("Contracts", (sys.executable, "scripts/validate_contracts.py"), "."),
    ("Docs", (sys.executable, "scripts/validate_docs.py"), "."),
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
        env = self.without_tokens()
        if args[0] == "push" and (token := os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
            index = int(env.get("GIT_CONFIG_COUNT", "0"))
            credentials = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
            env["GIT_CONFIG_COUNT"] = str(index + 1)
            env[f"GIT_CONFIG_KEY_{index}"] = "http.https://github.com/.extraheader"
            env[f"GIT_CONFIG_VALUE_{index}"] = f"AUTHORIZATION: basic {credentials}"
        return self._call("git", "--literal-pathspecs", "-c", "core.hooksPath=/dev/null", *args, check=check, env=env)

    def gh(self, *args, check=True):
        return self._call("gh", *args, check=check, env=os.environ.copy())

    def _call(self, *args, check, env=None):
        return subprocess.run(args, cwd=self.root, check=check, capture_output=True, text=True, env=env)

    @staticmethod
    def without_tokens():
        return {key: value for key, value in os.environ.items() if key not in {"GH_TOKEN", "GITHUB_TOKEN"}}

    def gates(self):
        env = self.without_tokens()
        env.update(NEXT_TELEMETRY_DISABLED="1")
        for name, command, directory in GATES:
            print(f"Running gate: {name}", flush=True)
            subprocess.run(command, cwd=self.root / directory, env=env, check=True)
        return [name for name, _, _ in GATES]


def check_location(path, *, allow_missing=False, directory=False):
    for parent in (*reversed(path.parents), path):
        try:
            mode = parent.lstat().st_mode
        except FileNotFoundError:
            if allow_missing:
                return
            raise
        if stat.S_ISLNK(mode):
            raise ValueError(f"symlink refused: {parent}")
        if parent != path or directory:
            if not stat.S_ISDIR(mode):
                raise ValueError(f"expected directory: {parent}")
        elif not stat.S_ISREG(mode):
            raise ValueError(f"expected regular file: {path}")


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
            if not managed_directory(relative):
                raise ValueError(f"unmanaged artifact path: {relative.as_posix()!r}")
        for name in sorted(names):
            path = Path(directory) / name
            check_location(path)
            relative = checked_relative(path.relative_to(tree).as_posix())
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


def checkout_batch(runner, branch, default):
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
    if expected := os.environ.get("HUB_INSPECT_SHA"):
        if runner.git("rev-parse", main_ref).stdout.strip() != expected:
            raise ValueError("Hub default branch advanced after inspection; run the batch again")
    day_ref = f"refs/remotes/origin/{branch}"
    exists = runner.git("show-ref", "--verify", "--quiet", day_ref, check=False)
    if exists.returncode not in {0, 1}:
        raise ValueError("could not resolve the remote batch branch")
    start = day_ref if exists.returncode == 0 else main_ref
    # Check what the batch branch contains before switching to it.
    merge_base = runner.git("merge-base", main_ref, start).stdout.strip()
    prior = {
        checked_relative(path) for path in runner.git(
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
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        # Replacing the directory entry also avoids writing through a hard link.
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".sync-", delete=False) as file:
            file.write(data)
        temporary = Path(file.name)
        try:
            temporary.chmod(0o644)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        runner.git("add", "--", relative.as_posix())


def bounded_lines(entries, total, limit, label):
    lines = []
    for line in entries:
        limit -= len(line.encode("utf-8")) + 1
        if limit < 0:
            break
        lines.append(line)
    if omitted := total - len(lines):
        lines.append(f"- … and {omitted} more {label}. See `impact.json` in the run artifact.")
    return lines


def changed_source_lines(documents):
    for doc in documents:
        for source in doc["sources"]:
            if source["classification"] == "changed":
                locator = one_line(source["new"]["locator"])
                # Use a delimiter longer than any run in the untrusted locator.
                ticks = "`" * (1 + max(map(len, re.findall(r"`+", locator)), default=0))
                yield f"- `{source['ref']}` in `{doc['doc_id']}` changed → {ticks} {locator} {ticks}"


def pr_body(impact, gates):
    repository = impact["repository"]
    url = f"https://github.com/{repository}"
    base, head = impact["base"], impact["head"]
    prs = impact["pr_numbers"]
    documents = impact["documents"]
    changed = sum(source["classification"] == "changed" for doc in documents for source in doc["sources"])
    lines = [
        f"## Docs sync · {impact['batch_date']}",
        "",
        f"- Base [{base[:7]}]({url}/commit/{base})",
        f"- Head [{head[:7]}]({url}/commit/{head})",
        "- Model usage: no model call",
        "",
        "### Merged PRs in range",
        *(bounded_lines((f"- [#{pr}]({url}/pull/{pr})" for pr in prs), len(prs), 6_000, "merged PRs")
          if prs else ["- None parsed"]),
        "",
        "### Document impact",
        *bounded_lines((f"- `{doc['doc_id']}` — **{doc['decision']}**" for doc in documents),
                       len(documents), 4_000, "documents"),
    ]
    if changed:
        lines.extend(["", "### Changed sources",
                      *bounded_lines(changed_source_lines(documents), changed, 14_000, "changed sources")])
    lines.extend([
        "", "### Reviewer checks",
        "- Review the new source ranges, draft page claims and any catalog items marked unknown.",
        "- Reconcile curated prose with the change summary and approve the docs PR before merge.",
    ])
    if impact["storybook"]["carried_forward"]:
        lines.append("- The Storybook index was carried forward. Story IDs were not re-verified at head.")
    lines.extend(["", "### Gates", *(f"- {gate}: passed" for gate in gates), ""])
    return "\n".join(lines)


def update_pr(runner, repository, default, branch, title, body):
    result = runner.gh("pr", "list", "--repo", repository, "--state", "open", "--limit", "1000",
                       "--json", "number,url,headRefName,baseRefName,isCrossRepository")
    prs = [pr for pr in vc.parse_json(result.stdout) if not pr["isCrossRepository"] and pr["baseRefName"] == default]
    active = next((pr for pr in prs if pr["headRefName"] == branch), None)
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
            line = f"GitHub Actions cannot create pull requests here. Open {compare}"
            print(line)
            if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
                with Path(summary).open("a", encoding="utf-8") as file:
                    file.write(f"\n{line}\n")
            return
        url = result.stdout.strip()
    for pr in prs:
        earlier = pr["headRefName"]
        if re.fullmatch(r"docs-sync/\d{4}-\d{2}-\d{2}", earlier) and earlier < branch:
            runner.gh("pr", "close", str(pr["number"]), "--repo", repository,
                      "--comment", f"Superseded by {url}.")


def publish(run_dir, root, *, dry_run=False, runner=None):
    impact, files, removals = artifact_files(run_dir.absolute())
    if impact["decision"] != "publish":
        print(f"Nothing to publish: {impact['decision']}")
        return
    _, allowlist = load_policy(root / "automation/policy/sources.json")
    if vc.repository_key(impact["repository"]) not in allowlist:
        raise ValueError("impact repository is not on the source allowlist")
    batch = impact["batch_date"]
    if date.fromisoformat(batch).isoformat() != batch:
        raise ValueError("batch date must use YYYY-MM-DD")
    branch = f"docs-sync/{batch}"
    default = os.environ.get("HUB_DEFAULT_BRANCH", "main")
    repository = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO)
    if not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+", repository):
        raise ValueError("invalid Hub repository")
    root = root.resolve()
    runner = runner or Runner(root)
    main_ref, prior, merged = checkout_batch(runner, branch, default)
    stage_tree(runner, root, main_ref, prior, files, removals)
    gates = runner.gates()
    diff = runner.git("diff", "--cached", "--stat").stdout
    if not diff and not dry_run:
        print("Batch branch already matches the proposed tree.")
    body = pr_body(impact, gates)
    if dry_run:
        print((diff or "(empty diff)\n") + "\n" + body)
    title = f"docs: sync {batch}"
    if diff:
        runner.git(*BOT_CONFIG, "commit", "-m", title)
    if not dry_run:
        comparison = runner.git("diff", "--quiet", main_ref, "HEAD", "--", check=False)
        if comparison.returncode == 0:
            return
        if comparison.returncode != 1:
            raise ValueError("could not compare the batch tree against the default branch")
        if diff or merged:
            runner.git("push", "origin", f"HEAD:refs/heads/{branch}")
        update_pr(runner, repository, default, branch, title, body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        publish(args.run_dir, args.hub_root, dry_run=args.dry_run)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        print(f"publish failed: {one_line(detail).strip()}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
