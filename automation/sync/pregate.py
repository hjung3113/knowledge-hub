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
    # Refuse before changing anything, so an existing ignored file keeps its bytes; check again for new targets.
    paths = [relative.as_posix() for relative in sorted(files)]
    refuse_ignored(root, paths)
    # Mirror publish.stage_tree: remove only tracked paths, and refuse a target Git ignores (its `git add` fails).
    for relative in sorted(removals):
        if hub_git(root, "ls-files", "--", relative.as_posix()).stdout:
            (root / relative).unlink()
    for relative, data in sorted(files.items()):
        write_projected_file(root / relative, data)
    refuse_ignored(root, paths)
    env = Runner.gate_env()
    for _, command, directory in TREE_GATES:
        result = subprocess.run(command, cwd=root / directory, env=env, check=False)
        if result.returncode:
            return result.returncode
    return 0


def refuse_ignored(root, paths):
    # check-ignore rejects the --literal-pathspecs that hub_git always passes; ls-files accepts it.
    listed = hub_git(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", *paths).stdout
    if ignored := sorted(path for path in listed.split("\0") if path):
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
