"""Append usage on the journal branch using an isolated Git index."""

from collections import defaultdict
import os
from pathlib import Path
import subprocess
import tempfile

from automation.sync.journal import JOURNAL_BRANCH, JOURNAL_REF, branch_entries, entry_json, usage_date


def append_to_branch(runner, pending):
    if not pending:
        return
    # Workflow concurrency serializes sync jobs. A non-fast-forward still
    # protects against other writers, without overriding their history.
    for attempt in range(3):
        tip = runner.git("rev-parse", "--verify", JOURNAL_REF, check=False)
        parent = tip.stdout.strip() if tip.returncode == 0 else None
        files = branch_entries(runner.root, commit=parent) if parent else {}
        existing = {key: entry for _, entries in files.values() for key, entry in entries.items()}
        additions = defaultdict(list)
        for key, entry in pending.items():
            if key in existing:
                if existing[key] != entry:
                    raise ValueError("conflicting usage for a recorded job ID")
                continue
            additions[f"journal/{usage_date(entry).isoformat()[:7]}.jsonl"].append(entry)
        if not additions:
            return
        commit = write_commit(runner.root, parent, files, additions)
        push = runner.git("push", "origin", f"{commit}:refs/heads/{JOURNAL_BRANCH}", check=False)
        if push.returncode == 0:
            return
        if attempt < 2:
            runner.git("fetch", "--no-tags", "origin", f"refs/heads/{JOURNAL_BRANCH}:{JOURNAL_REF}", check=False)
    raise ValueError("usage journal push failed")


def write_commit(root, parent, files, additions):
    with tempfile.TemporaryDirectory(prefix="sync-journal-") as directory:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(directory) / "index"))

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
        tree = git("write-tree")
        return git("commit-tree", tree, *(("-p", parent) if parent else ()), "-m", "docs: append sync usage")
