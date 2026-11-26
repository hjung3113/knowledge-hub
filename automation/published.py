"""Read prior Hub approval inputs from one immutable commit."""

import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from automation.collectors._git import read_tree_blobs


@contextmanager
def published_tree(root, *, allow_directory=False):
    marker = root / ".git"
    if not marker.exists() and not marker.is_symlink():
        if not allow_directory:
            raise ValueError("Hub checkout has no Git metadata; use --directory-baseline for a trusted fixture")
        yield root, None
        return

    revision = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(root), "rev-parse", "--verify", "HEAD^{commit}"],
        text=True,
    ).strip()
    blobs = read_tree_blobs(root, revision, pathspecs=(
        "atlas/bundles", "atlas/catalog", "atlas/db", "atlas/models", "atlas/snapshots", "atlas/specs",
        "apps/docs/content/docs", "automation/policy/sources.json",
    ))
    with tempfile.TemporaryDirectory(prefix="hub-published-") as directory:
        tree = Path(directory)
        for relative, blob in blobs.items():
            if blob.is_symlink:
                raise ValueError(f"published approval input must be a regular file: {relative}")
            path = tree / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(blob.data)
        yield tree, revision
