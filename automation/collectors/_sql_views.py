"""Deterministic Postgres view extractor over SQL migration files."""
from __future__ import annotations

import re

_IDENT = r'(?:"([^"]+)"|([A-Za-z_][A-Za-z0-9_$]*))'
_QUALIFIED = rf"{_IDENT}(?:\s*\.\s*{_IDENT})?"

CREATE_VIEW_RE = re.compile(
    rf"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:TEMP|TEMPORARY)\s+)?(?:MATERIALIZED\s+)?VIEW\s+"
    rf"(?:IF\s+NOT\s+EXISTS\s+)?({_QUALIFIED})(?![A-Za-z0-9_$])",
    re.IGNORECASE,
)
DROP_VIEW_RE = re.compile(
    rf"\bDROP\s+(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+EXISTS\s+)?([^;]+)",
    re.IGNORECASE,
)
QUALIFIED_RE = re.compile(_QUALIFIED)


def mask_sql_comments_and_strings(sql: str) -> str:
    """Replace SQL comments and string literals with spaces while preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        # -- line comment
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] != "\n":
                out.append(" ")
                i += 1
            continue
        # /* block comment */ (supports nesting in Postgres)
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            depth = 1
            out.extend("  ")
            i += 2
            while i < n and depth > 0:
                if sql[i] == "/" and i + 1 < n and sql[i + 1] == "*":
                    depth += 1
                    out.extend("  ")
                    i += 2
                elif sql[i] == "*" and i + 1 < n and sql[i + 1] == "/":
                    depth -= 1
                    out.extend("  ")
                    i += 2
                else:
                    out.append("\n" if sql[i] == "\n" else " ")
                    i += 1
            continue
        # 'single-quoted string'
        if ch == "'":
            out.append(" ")
            i += 1
            while i < n:
                if sql[i] == "'" and i + 1 < n and sql[i + 1] == "'":
                    out.extend("  ")
                    i += 2
                elif sql[i] == "'":
                    out.append(" ")
                    i += 1
                    break
                else:
                    out.append("\n" if sql[i] == "\n" else " ")
                    i += 1
            continue
        # $tag$...$tag$ dollar-quoted string
        if ch == "$":
            tag_match = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", sql[i:])
            if tag_match:
                tag = tag_match.group(0)
                end = sql.find(tag, i + len(tag))
                stop = end + len(tag) if end != -1 else n
                for c in sql[i:stop]:
                    out.append("\n" if c == "\n" else " ")
                i = stop
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _extract_qualified_name(match: re.Match[str]) -> tuple[str, str]:
    first = match.group(1) or match.group(2)
    second = match.group(3) or match.group(4)
    if second is not None:
        return first, second
    return "public", first


def extract_views(migration_files: list[tuple[str, str]]) -> list[dict[str, str]]:
    """Extract active Postgres views from ordered (path, sql_text) migration pairs."""
    active: dict[tuple[str, str], dict[str, str]] = {}
    for path, raw_sql in sorted(migration_files, key=lambda item: item[0]):
        masked = mask_sql_comments_and_strings(raw_sql)
        events: list[tuple[int, str, re.Match[str]]] = []
        for m in CREATE_VIEW_RE.finditer(masked):
            events.append((m.start(), "create", m))
        for m in DROP_VIEW_RE.finditer(masked):
            events.append((m.start(), "drop", m))
        events.sort(key=lambda item: item[0])
        for pos, kind, match in events:
            if kind == "create":
                # Re-match against masked substring starting at group(1)
                name_match = QUALIFIED_RE.match(match.group(1))
                if not name_match:
                    continue
                schema, view = _extract_qualified_name(name_match)
                line = masked[:pos].count("\n") + 1
                active[(schema, view)] = {
                    "schema": schema,
                    "view": view,
                    "locator": f"{path}#L{line}",
                }
            else:
                target_clause = re.split(r"\b(?:CASCADE|RESTRICT)\b", match.group(1), maxsplit=1, flags=re.IGNORECASE)[0]
                for part in target_clause.split(","):
                    stripped = part.strip()
                    if not stripped:
                        continue
                    name_match = QUALIFIED_RE.fullmatch(stripped)
                    if name_match:
                        schema, view = _extract_qualified_name(name_match)
                        active.pop((schema, view), None)
    return [active[key] for key in sorted(active)]
