"""Validate the deterministic docs overlay before any paid calls."""

import argparse
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from automation.render import one_line
from automation.sync.artifacts import check_location
from automation.sync.hub_git import hub_git
from automation.sync.publish import TREE_GATES, Runner, artifact_files, write_projected_file

# Untracked installs the validators need (the MDX parser in apps/docs).
NODE_DEPENDENCIES = (Path("apps/docs/node_modules"),)


def pregate(run_dir, root):
    """Apply the proposed tree to a disposable projection of the Hub HEAD and run the tree gates there."""
    impact, files, removals = artifact_files(run_dir.absolute())
    if impact["decision"] != "publish":
        return 0
    root = root.resolve()
    top = hub_git(root, "rev-parse", "--show-toplevel", check=False)
    if top.returncode or Path(top.stdout.rstrip("\n")).resolve() != root:
        raise ValueError("Hub root must be a git checkout root")
    if hub_git(root, "status", "--porcelain", "--untracked-files=all").stdout:
        raise ValueError("pregate requires a clean git checkout")
    refuse_ignored(root, sorted(files))
    with tempfile.TemporaryDirectory(prefix="hub-pregate-") as temporary:
        # The projection holds only tracked files, so the overlay can never replace local or ignored bytes.
        project = Path(temporary).resolve() / "hub"
        archive = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=root, check=True,
                                 capture_output=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(project, filter="data")
        for relative in sorted(files.keys() | removals):
            check_location(project / relative, allow_missing=True)
        # Mirror publish.stage_tree: tracked removals, then the projected files.
        for relative in sorted(removals):
            if hub_git(root, "ls-files", "--", relative.as_posix()).stdout:
                (project / relative).unlink()
        for relative, data in sorted(files.items()):
            write_projected_file(project / relative, data)
        for relative in NODE_DEPENDENCIES:
            if (root / relative).is_dir():
                (project / relative).symlink_to(root / relative, target_is_directory=True)
        env = Runner.gate_env()
        for _, command, directory in TREE_GATES:
            result = subprocess.run(command, cwd=project / directory, env=env, check=False)
            if result.returncode:
                return result.returncode
    return 0


def refuse_ignored(root, targets):
    """Refuse an overlay target Git would not add, as the publisher's `git add` would."""
    # check-ignore takes paths on stdin, not pathspecs, and refuses literal pathspec mode.
    env = {key: value for key, value in os.environ.items() if key != "GIT_LITERAL_PATHSPECS"}
    result = subprocess.run(["git", "check-ignore", "--stdin", "-z"], cwd=root, env=env, check=False,
                            input="\0".join(relative.as_posix() for relative in targets) + "\0",
                            capture_output=True, text=True)
    if result.returncode not in {0, 1}:
        raise ValueError("could not check overlay paths against Git ignore rules")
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
