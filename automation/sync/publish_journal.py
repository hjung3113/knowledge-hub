"""Append usage on the journal branch using an isolated Git index."""

from collections import defaultdict
import os
from pathlib import Path
import subprocess
import tempfile

from automation.collectors.snapshot import dump_json
from automation.sync.artifacts import JOURNAL_RESULTS, managed_path
from automation.sync.journal import (
    JOURNAL_BRANCH, branch_entries, entry_json, read_prices, read_ref_json, settles, usage_date,
)


def append_to_branch(runner, pending, results, *, parent):
    if not pending and not results:
        return
    files = branch_entries(runner.root, commit=parent) if parent else {}
    existing = {key: entry for _, entries in files.values() for key, entry in entries.items()}
    prices = read_prices(runner.root)
    additions = defaultdict(list)
    for key, entry in pending.items():
        if key in existing:
            if existing[key] == entry:
                continue
            if not settles(existing[key], entry, prices):
                raise ValueError("conflicting usage for a recorded job ID")
        additions[f"journal/{usage_date(entry).isoformat()[:7]}.jsonl"].append(entry)
    new_results = {}
    for path, value in results.items():
        if path.parent != JOURNAL_RESULTS or not managed_path(path):
            raise ValueError("unmanaged journal result path")
        if parent and runner.git("cat-file", "-e", f"{parent}:{path.as_posix()}", check=False).returncode == 0:
            if read_ref_json(runner.root, parent, path) != value:
                raise ValueError("conflicting journal result")
        else:
            new_results[path] = value
    if not additions and not new_results:
        return
    commit = write_commit(runner.root, parent, files, additions, new_results)
    # A non-fast-forward leaves the other writer's history intact. A publish
    # rerun can get the updated ref via the authenticated checkout.
    push = runner.git("push", "origin", f"{commit}:refs/heads/{JOURNAL_BRANCH}", check=False)
    if push.returncode:
        raise ValueError("usage journal push failed; the remote journal was not updated by this job")


def write_commit(root, parent, files, additions, results):
    with tempfile.TemporaryDirectory(prefix="sync-journal-") as directory:
        env = {key: value for key, value in os.environ.items() if key not in {"GH_TOKEN", "GITHUB_TOKEN"}}
        env["GIT_INDEX_FILE"] = str(Path(directory) / "index")

        def git(*args, data=None):
            result = subprocess.run(
                ["git", "--no-replace-objects", "-c", "core.hooksPath=/dev/null",
                 "-c", "user.name=github-actions[bot]",
                 "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                 "-c", "commit.gpgsign=false", "-C", str(root), *args],
                input=data, text=True, capture_output=True, check=True, env=env, encoding="utf-8",
            )
            return result.stdout.strip()

        git("read-tree", parent or "--empty")
        for path, entries in sorted(additions.items()):
            old = files.get(path, ("", {}))[0]
            if old and not old.endswith("\n"):
                raise ValueError("usage journal lacks terminating newline")
            blob = git("hash-object", "-w", "--stdin", data=old + "".join(map(entry_json, entries)))
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
        for path, value in sorted(results.items()):
            blob = git("hash-object", "-w", "--stdin", data=dump_json(value))
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path.as_posix()}")
        tree = git("write-tree")
        return git("commit-tree", tree, *(("-p", parent) if parent else ()), "-m", "docs: append sync usage")
