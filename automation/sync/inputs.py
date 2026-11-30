"""Git facts and source-level impact calculations."""

import re
import subprocess
from functools import lru_cache

from automation.collectors._git import split_lines_keepends
from automation.verification import excerpt_hash
from automation.collectors.bundle import vc
from automation.collectors.snapshot import build_db_views_snapshot
from automation.render import defining_git


def git(repo, *args, binary=False, check=True):
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args],
        capture_output=True, check=check,
    )
    if not check:
        return result.returncode
    return result.stdout if binary else result.stdout.decode("utf-8")


def changed_paths(repo, base, head):
    fields = git(repo, "diff-tree", "-r", "--no-commit-id", "--no-ext-diff", "--no-textconv",
                 "--name-status", "-z", "-M", base, head, "--", binary=True).split(b"\0")
    paths = []
    offset = 0
    while offset < len(fields) - 1:
        code = fields[offset].decode("ascii")
        old = fields[offset + 1]
        offset += 2
        new = old
        if code.startswith("R"):
            new = fields[offset]
            offset += 1
        change = {"status": code, "old_path": None, "new_path": None}
        for side, path in (("old_path", None if code == "A" else old), ("new_path", None if code == "D" else new)):
            if path is not None:
                try:
                    change[side] = path.decode("utf-8")
                except UnicodeDecodeError:
                    change[f"uncitable_{side}"] = repr(path)
        paths.append(change)
    return paths


def range_commits(repo, base, head):
    fields = git(repo, "log", "-z", "--topo-order", "--format=%H%x00%P%x00%s", f"{base}..{head}",
                 binary=True).split(b"\0")
    commits = []
    for offset in range(0, len(fields) - 1, 3):
        sha, parents, subject = (value.decode("utf-8", errors="replace") for value in fields[offset:offset + 3])
        # A squash suffix or conventional merge subject identifies the merged PR.
        match = re.search(r"\(#([1-9]\d*)\)$", subject) or re.match(r"Merge pull request #([1-9]\d*)\b", subject)
        if parents:
            changes = changed_paths(repo, parents.split()[0], sha)
        else:
            changes = []
        commits.append(dict(sha=sha, subject=subject, pr_numbers=[int(match[1])] if match else [], paths=changes))
    return commits


@lru_cache(maxsize=128)
def hunks(repo, old_id, new_id):
    diff = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--text", "--unified=0",
               "--diff-algorithm=myers", "--no-indent-heuristic", old_id, new_id, binary=True)
    pattern = rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@"
    for_match = re.findall(pattern, diff, re.MULTILINE)
    return tuple((int(a), int(b or 1), int(c), int(d or 1)) for a, b, c, d in for_match)


def mapped_range(start, end, old_count, edits):
    """Map a one-based inclusive range across zero-context Git hunks."""
    fragments = []
    old_cursor = new_cursor = 1
    for old_start, old_len, new_start, new_len in (*edits, (old_count + 1, 0, 0, 0)):
        boundary = old_start if old_len or old_start > old_count else old_start + 1
        first, last = max(start, old_cursor), min(end, boundary - 1)
        if first <= last:
            shift = new_cursor - old_cursor
            fragments.append((first + shift, last + shift))
        if new_len and (
            (old_len and start <= old_start + old_len - 1 and old_start <= end)
            or (not old_len and start <= old_start < end)
        ):
            fragments.append((new_start, new_start + new_len - 1))
        old_cursor = boundary + old_len
        new_cursor = new_start + new_len if new_len else new_start + 1
    return (fragments[0][0], fragments[-1][1]) if fragments else None


def unique_excerpt_range(old_data, new_data, start, end):
    """Find an exact, unique match for the cited lines in the head blob."""
    excerpt = split_lines_keepends(old_data)[start - 1:end]
    lines = split_lines_keepends(new_data)
    width = len(excerpt)
    match = None
    for offset in range(len(lines) - width + 1):
        if lines[offset] == excerpt[0] and lines[offset:offset + width] == excerpt:
            if match is not None:
                return None
            match = (offset + 1, offset + width)
    return match


def git_impact(repo, loc, base_blobs, head_blobs, renames):
    path = loc["path"]
    old = base_blobs.get(path)
    if old is None or old.is_symlink:
        raise ValueError(f"invalid base Git source {loc['ref']}")
    new_path = renames.get(path, path)
    new = head_blobs.get(new_path)
    if "start_line" not in loc:
        return old.sha256, new.sha256 if new and not new.is_symlink else None, dict(loc, path=new_path)
    start, end = loc["start_line"], loc.get("end_line", loc["start_line"])
    if old.is_binary or not 1 <= start <= end <= old.line_count:
        raise ValueError(f"invalid base line range for {loc['ref']}")
    before = excerpt_hash(old.data, start, end)
    if not new or new.is_symlink or new.is_binary:
        return before, None, None
    mapped = mapped_range(start, end, old.line_count, hunks(repo, old.blob_id, new.blob_id))
    if not mapped:
        mapped = unique_excerpt_range(old.data, new.data, start, end)
    if not mapped:
        return before, None, None
    first, last = mapped
    result = dict(loc, path=new_path, start_line=first)
    if first != last or "end_line" in loc:
        result["end_line"] = last
    return before, excerpt_hash(new.data, first, last), result


def source_locator(loc, headers, entry=None):
    if loc["kind"] != "git":
        if loc["kind"] in {"endpoint", "storybook"}:
            return headers[loc["kind"]]["locator"]
        return entry.get("locator", headers[loc["kind"]]["locator"])
    path = loc["path"]
    if "start_line" in loc:
        path += f"#L{loc['start_line']}"
        if "end_line" in loc:
            path += f"-L{loc['end_line']}"
    return path


def with_legacy_view_hashes(recorded, base_blobs, repository, base):
    """Recover unambiguous legacy hashes using the same extraction at the pinned base."""
    if all("content_hash" in entry for entry in recorded):
        return recorded
    extracted = build_db_views_snapshot(base_blobs, repository, base).get("unresolved", ())
    recovered = []
    for entry in recorded:
        blob = base_blobs.get(entry["file"])
        if "content_hash" in entry or blob is None or blob.is_binary:
            recovered.append(entry)
            continue
        hashes = {
            candidate["content_hash"] for candidate in extracted
            if {key: value for key, value in candidate.items() if key != "content_hash"} == entry
        }
        recovered.append(dict(entry, content_hash=hashes.pop()) if len(hashes) == 1 else entry)
    return recovered


def unresolved_view_change(loc, changes, recorded):
    for change in changes:
        if change.get("content_hash") and change in recorded:
            continue
        source = change.get("source", {})
        target = change.get("target", {})
        if loc["view"] in (source.get("view"), target.get("view")) or (
            "view" not in source and source.get("schema", loc["schema"]) == loc["schema"]
        ):
            return change
    return None


def analyze_source(repo, loc, repository, base, head, base_blobs, head_blobs, renames, before, after):
    kind = loc["kind"]
    if vc.repository_key(loc.get("repository", repository)) != vc.repository_key(repository):
        raise ValueError(f"source {loc['ref']} uses a different repository")
    if loc.get("revision", base).lower() != base:
        raise ValueError(f"source {loc['ref']} does not match base revision")
    old_entry = new_entry = None
    if kind == "git":
        old_hash, new_hash, relocated = git_impact(repo, loc, base_blobs, head_blobs, renames)
    else:
        if kind not in before:
            raise ValueError(f"no base snapshot for {kind} source {loc['ref']}")
        fields = vc.SNAPSHOT_TYPES[kind][4]
        identifier = tuple(loc[field] for field in fields)
        old_entry = before[kind]["entries"].get(identifier)
        if old_entry is None:
            raise ValueError(f"invalid base {kind} source {loc['ref']}")
        new_entry = after.get(kind, {}).get("entries", {}).get(identifier)
        old_hash = vc.canonical_json_hash(old_entry)
        new_hash = vc.canonical_json_hash(new_entry) if new_entry is not None else None
        relocated = dict(loc)

    old_locator = source_locator(loc, before, old_entry)
    if loc.get("locator", old_locator) != old_locator:
        raise ValueError(f"source {loc['ref']} has a stale base locator")
    old = dict(loc, locator=old_locator, repository=repository, revision=base, content_hash=old_hash)
    if kind == "storybook" and (observed := before[kind]["observed_revision"].lower()) != base:
        old["observed_revision"] = observed
    if kind == "db_view" and (change := unresolved_view_change(
        loc, after[kind]["unresolved_view_changes"], before[kind]["unresolved_view_changes"],
    )):
        return dict(ref=loc["ref"], kind=kind, classification="missing", old=old, new=None,
                    hold_reason=f"Unresolved view change at {change['file']}#L{change['line']}")
    new = None
    if new_hash is None:
        classification = "missing"
    else:
        new_locator = source_locator(relocated, after, new_entry)
        new = dict(relocated, locator=new_locator, repository=repository, revision=head, content_hash=new_hash)
        if kind == "storybook" and (observed := after[kind]["observed_revision"].lower()) != head:
            new["observed_revision"] = observed
        if old_hash != new_hash:
            classification = "changed"
        else:
            classification = "unchanged" if old_locator == new_locator else "moved"
    return dict(ref=loc["ref"], kind=kind, classification=classification, old=old, new=new)


def touching_commits(source, commits):
    paths = set()
    for side in ("old", "new"):
        loc = source[side]
        if loc is None or loc["kind"] == "storybook":
            continue
        if loc["kind"] == "git":
            paths.add(loc["path"])
        elif defining := defining_git(loc):
            paths.add(defining["path"])
        elif loc["kind"] == "endpoint":
            paths.add(loc["locator"])
    touched = []
    for commit in commits:
        for change in commit["paths"]:
            candidates = {change["old_path"], change["new_path"]} - {None}
            if candidates & paths:
                touched.append(commit)
                paths.update(candidates)
                break
    return touched
