"""Validate the deterministic docs overlay before any paid calls."""

import argparse
import subprocess
import sys
from pathlib import Path

from automation.render import one_line
from automation.sync.artifacts import check_location
from automation.sync.hub_git import hub_git
from automation.sync.publish import TREE_GATES, Runner, artifact_files, write_projected_file


def pregate(run_dir, root):
    impact, files, removals = artifact_files(run_dir.absolute())
    if impact["decision"] != "publish":
        return 0
    root = root.resolve()
    top = hub_git(root, "rev-parse", "--show-toplevel", check=False)
    if top.returncode or Path(top.stdout.rstrip("\n")).resolve() != root:
        raise ValueError("Hub root must be a git checkout root")
    if hub_git(root, "status", "--porcelain", "--untracked-files=all").stdout:
        raise ValueError("pregate requires a clean git checkout")
    for relative in sorted(files.keys() | removals):
        check_location(root / relative, allow_missing=True)
    # Refuse before changing anything, so a refused run leaves every path as it was.
    refuse_ignored(root, sorted(files))
    # Mirror publish.stage_tree: remove only tracked paths; the publisher's `git add` refuses an ignored target.
    for relative in sorted(removals):
        if hub_git(root, "ls-files", "--", relative.as_posix()).stdout:
            (root / relative).unlink()
    for relative, data in sorted(files.items()):
        write_projected_file(root / relative, data)
    env = Runner.gate_env()
    for _, command, directory in TREE_GATES:
        result = subprocess.run(command, cwd=root / directory, env=env, check=False)
        if result.returncode:
            return result.returncode
    return 0


def refuse_ignored(root, targets):
    """Refuse an overlay target Git ignores, whether or not it exists yet."""
    paths = [relative.as_posix() for relative in targets]
    # check-ignore rejects the --literal-pathspecs that hub_git always adds; --stdin passes paths, not pathspecs.
    result = subprocess.run(["git", "check-ignore", "--stdin", "-z"], cwd=root, check=False,
                            input="\0".join(paths) + "\0", capture_output=True, text=True)
    if result.returncode not in {0, 1}:
        raise ValueError("could not check overlay paths against Git ignore rules")
    # On a case-insensitive volume Git sets core.ignorecase, so `local.json` matches a rule for `Local.json`.
    if ignored := sorted(path for path in result.stdout.split("\0") if path):
        raise ValueError("proposed path is ignored by Git: " + ", ".join(ignored))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--hub-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        return pregate(args.run_dir, args.hub_root)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"pregate failed: {one_line(str(exc))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
