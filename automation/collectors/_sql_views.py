"""Deterministic Postgres view extractor over SQL migration files."""
from __future__ import annotations

import re
from bisect import bisect_left

_IDENT = r'(?:"((?:[^"]|"")+)"|([A-Za-z_][A-Za-z0-9_$]*))'
_QUALIFIED = rf"{_IDENT}(?:\s*\.\s*{_IDENT})?"
_ALTER_VIEW = r"\bALTER\s+(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+EXISTS\s+)?"

CREATE_VIEW_RE = re.compile(
    rf"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:TEMP|TEMPORARY)\s+)?(?:MATERIALIZED\s+)?VIEW\s+"
    rf"(?:IF\s+NOT\s+EXISTS\s+)?({_QUALIFIED})(?![A-Za-z0-9_$])",
    re.IGNORECASE,
)
DROP_VIEW_RE = re.compile(
    rf"\bDROP\s+(?:MATERIALIZED\s+)?VIEW\s+(?:IF\s+EXISTS\s+)?([^;]+)",
    re.IGNORECASE,
)
ALTER_VIEW_RE = re.compile(
    rf"{_ALTER_VIEW}(?P<source>{_QUALIFIED})\s+(?:(?P<rename>RENAME\s+TO)|SET\s+SCHEMA)\b",
    re.IGNORECASE,
)
ALTER_TARGET_RE = re.compile(rf"\s*{_IDENT}\s*(?=;|$)")
DO_RE = re.compile(rf"(?:^|(?<=;))\s*(?P<do>DO\b)(?:\s+LANGUAGE\s+{_IDENT})?\s*", re.IGNORECASE)
DYNAMIC_CHANGE_RE = re.compile(
    rf"{_ALTER_VIEW}(?P<source>[^;]*?)"
    r"(?:(?P<rename>\bRENAME\b(?!\s+COLUMN\b)(?:\s+TO\b)?)|\bSET\s+SCHEMA\b)",
    re.IGNORECASE,
)
DYNAMIC_SCHEMA_RE = re.compile(rf"{_IDENT}\s*\.")
DYNAMIC_TARGET_RE = re.compile(rf"\s*{_IDENT}(?=\s*(?:[';]|$))")
QUALIFIED_RE = re.compile(_QUALIFIED)
QUOTED_IDENT_RE = re.compile(r'"(?:[^"]|"")*"')


def _mask_sql(sql: str, *, preserve_strings: bool = False) -> tuple[str, dict[int, str]]:
    """Mask comments and optionally strings, preserving offsets and string bodies."""
    out: list[str] = []
    bodies: dict[int, str] = {}
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == '"' and (quoted := QUOTED_IDENT_RE.match(sql, i)):
            out.append(quoted.group())
            i = quoted.end()
            continue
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
            start = i
            i += 1
            while i < n:
                if sql[i] == "'" and i + 1 < n and sql[i + 1] == "'":
                    i += 2
                elif sql[i] == "'":
                    i += 1
                    if not preserve_strings:
                        bodies[start] = sql[start + 1:i - 1].replace("''", "'")
                    break
                else:
                    i += 1
            out.extend(c if preserve_strings or c == "\n" else " " for c in sql[start:i])
            continue
        # $tag$...$tag$ dollar-quoted string
        if ch == "$":
            tag_match = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", sql[i:])
            if tag_match:
                tag = tag_match.group(0)
                end = sql.find(tag, i + len(tag))
                stop = end + len(tag) if end != -1 else n
                if end != -1 and not preserve_strings:
                    bodies[i] = sql[i + len(tag):end]
                out.extend(c if preserve_strings or c == "\n" else " " for c in sql[i:stop])
                i = stop
                continue
        out.append(ch)
        i += 1
    return "".join(out), bodies


def _identifier(quoted: str | None, bare: str | None) -> str:
    if quoted is not None:
        return quoted.replace('""', '"')
    assert bare is not None
    return bare.lower()


def _extract_qualified_name(match: re.Match[str]) -> tuple[str, str]:
    first = _identifier(match.group(1), match.group(2))
    if match.group(3) is not None or match.group(4) is not None:
        return first, _identifier(match.group(3), match.group(4))
    return "public", first


def _dynamic_changes(masked: str, bodies: dict[int, str], path: str) -> list[dict]:
    changes: list[dict] = []
    offsets = list(bodies)
    for block in DO_RE.finditer(masked):
        index = bisect_left(offsets, block.end("do"))
        if index == len(offsets) or offsets[index] >= block.end():
            continue
        body, _ = _mask_sql(bodies[offsets[index]], preserve_strings=True)
        line = masked.count("\n", 0, block.start("do")) + 1
        for match in DYNAMIC_CHANGE_RE.finditer(body):
            change = {"file": path, "line": line, "kind": "dynamic_alter"}
            source_text = match["source"].strip()
            source_match = QUALIFIED_RE.fullmatch(source_text)
            if source_match:
                schema, view = _extract_qualified_name(source_match)
                change["source"] = {"schema": schema, "view": view}
            elif schema_match := DYNAMIC_SCHEMA_RE.match(source_text):
                change["source"] = {"schema": _identifier(*schema_match.groups())}
            target_match = DYNAMIC_TARGET_RE.match(body, match.end())
            if target_match:
                name = _identifier(*target_match.groups())
                if match["rename"]:
                    target = {**change.get("source", {}), "view": name}
                else:
                    target = {**change.get("source", {}), "schema": name}
                change["target"] = target
            changes.append(change)
    return changes


def extract_views(migration_files: list[tuple[str, str]]) -> tuple[list[dict[str, str]], list[dict]]:
    """Return active views and unresolved name changes from (path, sql_text) migrations."""
    active: dict[tuple[str, str], dict[str, str]] = {}
    unresolved: list[dict] = []
    for path, raw_sql in sorted(migration_files, key=lambda item: item[0]):
        masked, bodies = _mask_sql(raw_sql)
        events: list[tuple[int, str, re.Match[str]]] = []
        for m in CREATE_VIEW_RE.finditer(masked):
            events.append((m.start(), "create", m))
        for m in DROP_VIEW_RE.finditer(masked):
            events.append((m.start(), "drop", m))
        for m in ALTER_VIEW_RE.finditer(masked):
            events.append((m.start(), "alter", m))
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
            elif kind == "drop":
                target_clause = re.split(r"\b(?:CASCADE|RESTRICT)\b", match.group(1), maxsplit=1, flags=re.IGNORECASE)[0]
                for part in target_clause.split(","):
                    stripped = part.strip()
                    if not stripped:
                        continue
                    name_match = QUALIFIED_RE.fullmatch(stripped)
                    if name_match:
                        schema, view = _extract_qualified_name(name_match)
                        active.pop((schema, view), None)
            else:
                source_match = QUALIFIED_RE.fullmatch(match["source"])
                assert source_match is not None
                schema, view = _extract_qualified_name(source_match)
                source = (schema, view)
                line = masked.count("\n", 0, pos) + 1
                rename = bool(match["rename"])
                change = {
                    "file": path,
                    "line": line,
                    "kind": "rename" if rename else "set_schema",
                    "source": {"schema": schema, "view": view},
                }
                target_match = ALTER_TARGET_RE.match(masked, match.end())
                if target_match is None:
                    unresolved.append(change)
                    continue
                name = _identifier(*target_match.groups())
                target = (schema, name) if rename else (name, view)
                if source not in active or (target != source and target in active):
                    change["target"] = {"schema": target[0], "view": target[1]}
                    unresolved.append(change)
                    continue
                del active[source]
                active[target] = {
                    "schema": target[0],
                    "view": target[1],
                    "locator": f"{path}#L{line}",
                }
        unresolved.extend(_dynamic_changes(masked, bodies, path))
    unresolved.sort(key=lambda change: (change["file"], change["line"]))
    return [active[key] for key in sorted(active)], unresolved
