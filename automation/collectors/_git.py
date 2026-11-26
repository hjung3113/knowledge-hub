"""Read-only git plumbing helpers for deterministic snapshot and bundle collection."""
from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

SHA_RE = re.compile(r"^[a-fA-F0-9]{40}$")


def content_hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class TreeBlob:
    path: str
    blob_id: str
    mode: str
    size: int
    data: bytes
    is_symlink: bool
    is_binary: bool
    line_count: int | None

    @property
    def sha256(self) -> str:
        return content_hash(self.data)


def validate_revision(revision: str) -> str:
    if not SHA_RE.fullmatch(revision):
        raise ValueError(f"invalid 40-hex Git revision: {revision!r}")
    return revision.lower()


def verify_commit_exists(repo_dir: Path, revision: str) -> str:
    rev = validate_revision(revision)
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), "cat-file", "-t", rev],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0 or proc.stdout.strip() != "commit":
        raise ValueError(f"revision {rev} is not a commit in {repo_dir}")
    return rev


def split_lines_keepends(data: bytes) -> list[bytes]:
    """Split file bytes on '\\n' preserving exact line endings (last empty tail omitted)."""
    if not data:
        return []
    parts = data.split(b"\n")
    if parts[-1] == b"":
        parts.pop()
        return [part + b"\n" for part in parts]
    return [part + b"\n" for part in parts[:-1]] + [parts[-1]]


def count_text_lines(data: bytes) -> int:
    return len(split_lines_keepends(data))


def is_binary_bytes(data: bytes) -> bool:
    if b"\x00" in data:
        return True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return False


def read_tree_blobs(
    repo_dir: Path, revision: str, *, uncitable_paths: set[str] | None = None, pathspecs=(),
) -> dict[str, TreeBlob]:
    """Read blobs with citable UTF-8 paths, including symlinks, at a commit SHA."""
    rev = validate_revision(revision)
    ls_proc = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo_dir), "ls-tree", "-r", "-z", "-l", rev, "--", *pathspecs],
        capture_output=True,
        check=True,
    )
    raw_entries = ls_proc.stdout.split(b"\x00")
    if raw_entries and raw_entries[-1] == b"":
        raw_entries.pop()

    parsed: list[tuple[str, str, int, str]] = []
    for raw_entry in raw_entries:
        meta_bytes, path_bytes = raw_entry.split(b"\t", 1)
        parts = meta_bytes.decode("ascii").split()
        mode, obj_type, oid, size_str = parts[0], parts[1], parts[2], parts[3]
        if obj_type != "blob":
            continue
        try:
            path = path_bytes.decode("utf-8")
        except UnicodeDecodeError:
            if uncitable_paths is not None:
                uncitable_paths.add(repr(path_bytes))
            continue
        parsed.append((mode, oid, int(size_str), path))

    unique_oids = sorted({oid for _, oid, _, _ in parsed})
    blob_bytes: dict[str, bytes] = {}
    if unique_oids:
        batch_input = ("\n".join(unique_oids) + "\n").encode("ascii")
        cat_proc = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(repo_dir), "cat-file", "--batch"],
            input=batch_input,
            capture_output=True,
            check=True,
        )
        buf = cat_proc.stdout
        pos = 0
        for expected_oid in unique_oids:
            nl = buf.index(b"\n", pos)
            header = buf[pos:nl].decode("ascii")
            pos = nl + 1
            oid_got, obj_type, size_got = header.split()
            if oid_got != expected_oid or obj_type != "blob":
                raise RuntimeError(f"unexpected cat-file header: {header!r}")
            size = int(size_got)
            data = buf[pos : pos + size]
            pos += size + 1  # trailing LF
            blob_bytes[expected_oid] = data

    blobs: dict[str, TreeBlob] = {}
    for mode, oid, size, path in sorted(parsed, key=lambda item: item[3]):
        data = blob_bytes[oid]
        if len(data) != size:
            raise RuntimeError(f"size mismatch for {path}: {len(data)} != {size}")
        is_symlink = mode == "120000"
        is_binary = False if is_symlink else is_binary_bytes(data)
        line_count = None if (is_symlink or is_binary) else count_text_lines(data)
        blobs[path] = TreeBlob(
            path=path,
            blob_id=oid,
            mode=mode,
            size=size,
            data=data,
            is_symlink=is_symlink,
            is_binary=is_binary,
            line_count=line_count,
        )
    return blobs
