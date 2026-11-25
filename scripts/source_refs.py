"""Convert bundle locators to Git SourceRef fields and compare their identity."""

import re


def git_fields(source):
    fields = dict(kind="git", repo=source["repository"], rev=source["revision"], path=source["path"])
    if "start_line" in source:
        fields["lines"] = f"L{source['start_line']}"
        if "end_line" in source:
            fields["lines"] += f"-L{source['end_line']}"
    return fields


def defining_git(source):
    if source["kind"] in {"git", "storybook", "document", "affine"}:
        return None
    # Git-derived snapshot entries can record a file with line coordinates.
    if match := re.fullmatch(r"(.+)#L([1-9]\d*)(?:-L([1-9]\d*))?", source.get("locator", "")):
        path, start, end = match.groups()
        fields = dict(repository=source["repository"], revision=source["revision"], path=path, start_line=int(start))
        if end:
            fields["end_line"] = int(end)
        return fields
    return None


def git_ref_key(fields: dict) -> tuple:
    """Identify a Git SourceRef by its revision, path and exact line range."""
    lines = fields.get("lines")
    if lines:
        first, _, last = lines.partition("-")
        lines = (first, last or first)
    return ("git", fields["repo"].lower(), fields["rev"].lower(), fields["path"], lines)
