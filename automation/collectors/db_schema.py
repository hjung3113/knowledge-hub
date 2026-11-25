"""Collect pinned Drizzle declarations and generate the database reference."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
import json
from pathlib import Path
import posixpath
import re
import subprocess
import sys

from ._db_migrations import NAME as SQL_NAME, apply_migrations
from ._git import validate_revision
from ._sql_views import CREATE_VIEW_RE, _mask_sql, _statement_end, extract_views
from .glossary import ROOT, write_or_check
from .db_schema_docs import CATALOG_DIR, DOC_DIR, page_verification, render
from .snapshot import dump_json

SCHEMA_DIR = "apps/platform-api/src/db/schema"
MIGRATION_DIR = "apps/platform-api/migrations"
IDENT = r"[A-Za-z_$][\w$]*"
LITERAL = r"""(?:'[^'\\]*'|"[^"\\]*")"""
SCHEMA = re.compile(rf"\bconst\s+({IDENT})\s*=\s*pgSchema\(\s*({LITERAL})\s*\)")
TABLE = re.compile(rf"\b(?:const\s+({IDENT})\s*=\s*)?({IDENT})\s*\.\s*table\s*(?=\()")
IMPORT = re.compile(r"""\bimport\s*(type\s+)?\{([^}]+)\}\s*from\s*['"](\.[^'"]+)['"]""")
TYPES = {
    "bigint": "bigint", "boolean": "boolean", "date": "date", "doublePrecision": "double precision",
    "integer": "integer", "jsonb": "jsonb", "smallint": "smallint", "text": "text",
    "uuid": "uuid", "timestamp": "timestamp", "tsvector": "tsvector", "vector": "vector",
}


def mask_ts_literals(raw: str) -> tuple[str, str]:
    """Return (code without comments, structure without comments/strings/regex literals)."""
    n = len(raw)
    code = list(raw)
    struct = list(raw)
    i = 0
    tmpl_braces: list[int] = []
    regex_keywords = {"return", "case", "throw", "typeof", "void", "delete", "in", "of", "await", "yield", "else", "do", "new"}

    def blank(pos_start: int, pos_end: int, *, only_struct: bool = False) -> None:
        for k in range(pos_start, pos_end):
            if raw[k] not in ("\r", "\n"):
                struct[k] = " "
                if not only_struct:
                    code[k] = " "

    def prev_non_space_token(idx: int) -> str:
        j = idx - 1
        while j >= 0 and struct[j] in " \t\r\n":
            j -= 1
        if j < 0:
            return ""
        if struct[j].isalnum() or struct[j] in "_$":
            k = j
            while k >= 0 and (struct[k].isalnum() or struct[k] in "_$"):
                k -= 1
            return raw[k + 1 : j + 1]
        return struct[j]

    def scan_template(pos: int) -> int:
        while pos < n:
            c = raw[pos]
            if c == "\\":
                blank(pos, min(pos + 2, n), only_struct=True)
                pos += 2
            elif c == "$" and pos + 1 < n and raw[pos + 1] == "{":
                blank(pos, pos + 2, only_struct=True)
                tmpl_braces.append(0)
                return pos + 2
            elif c == "`":
                struct[pos] = " "
                return pos + 1
            else:
                if c not in "\r\n":
                    struct[pos] = " "
                pos += 1
        return pos

    while i < n:
        ch = raw[i]
        nxt = raw[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            j = i + 2
            while j < n and raw[j] != "\n":
                j += 1
            blank(i, j)
            i = j
        elif ch == "/" and nxt == "*":
            j = raw.find("*/", i + 2)
            j = n if j == -1 else j + 2
            blank(i, j)
            i = j
        elif ch in ("'", '"'):
            q = ch
            j = i + 1
            while j < n:
                if raw[j] == "\\":
                    j += 2
                elif raw[j] == q:
                    j += 1
                    break
                else:
                    j += 1
            blank(i, j, only_struct=True)
            i = j
        elif ch == "`":
            struct[i] = " "
            i = scan_template(i + 1)
        elif ch == "{" and tmpl_braces:
            tmpl_braces[-1] += 1
            i += 1
        elif ch == "}" and tmpl_braces:
            if tmpl_braces[-1] == 0:
                tmpl_braces.pop()
                struct[i] = " "
                i = scan_template(i + 1)
            else:
                tmpl_braces[-1] -= 1
                i += 1
        elif ch == "/":
            prev = prev_non_space_token(i)
            if prev == "" or prev in "=(,[{:;!?&|+-*%^~<>}" or prev in regex_keywords:
                j = i + 1
                in_class = False
                closed = False
                while j < n and raw[j] not in "\r\n":
                    c = raw[j]
                    if c == "\\":
                        j += 2
                    elif c == "[":
                        in_class = True
                        j += 1
                    elif c == "]":
                        in_class = False
                        j += 1
                    elif c == "/" and not in_class:
                        j += 1
                        while j < n and raw[j].isalpha():
                            j += 1
                        closed = True
                        break
                    else:
                        j += 1
                if closed:
                    blank(i, j, only_struct=True)
                    i = j
                    continue
            i += 1
        else:
            i += 1
    return "".join(code), "".join(struct)


def mask(text: str) -> str:
    return re.sub(r"[^\r\n]", " ", text)


@dataclass
class Source:
    path: str
    raw: str
    code: str = field(init=False)
    structure: str = field(init=False)
    newlines: list[int] = field(init=False)

    def __post_init__(self):
        self.code, self.structure = mask_ts_literals(self.raw)
        self.structure = re.sub(r"(?<=\$type)<[^;\n]*?>\s*(?=\()", lambda m: mask(m[0]), self.structure)
        self.newlines = [m.start() for m in re.finditer("\n", self.raw)]

    def line(self, offset):
        return bisect_right(self.newlines, offset - 1) + 1

    def trim(self, start, end):
        code = self.code[start:end]
        return start + len(code) - len(code.lstrip()), start + len(code.rstrip())

    def fields(self, start, end):
        """Split commas at this level, ignoring nested expressions and literal contents."""
        stack = []
        for i in range(start, end):
            char = self.structure[i]
            if char in "([{":
                stack.append(char)
            elif char in ")]}":
                if not stack or stack.pop() != "([{"[")]}".index(char)]:
                    raise ValueError(f"Unbalanced TypeScript at {self.path}:{self.line(i)}")
            elif char == "," and not stack:
                span = self.trim(start, i)
                if span[0] < span[1]:
                    yield span
                start = i + 1
        if stack:
            raise ValueError(f"Unbalanced TypeScript at {self.path}:{self.line(start)}")
        span = self.trim(start, end)
        if span[0] < span[1]:
            yield span

    def end(self, start, limit):
        opening = self.structure[start]
        closing = ")]}"["([{".index(opening)]
        depth = 1
        for i in range(start + 1, limit):
            char = self.structure[i]
            depth += (char == opening) - (char == closing)
            if depth == 0:
                return i
        raise ValueError(f"Unclosed {opening} at {self.path}:{self.line(start)}")

    def object(self, start, end):
        return list(self.fields(start + 1, end - 1)) if self.code[start:end].startswith("{") and self.end(start, end) == end - 1 else []

    def call(self, start, limit):
        match = re.compile(rf"({IDENT})\s*").match(self.code, start, limit)
        if not match or match.end() >= limit:
            return None
        args_start = match.end()
        if self.code[args_start] == "<" and match[1] == "$type":
            # The type annotation controls TypeScript typing only.
            generic = re.compile(r"<[^;]*?>\s*(?=\()").match(self.code, args_start, limit)
            if generic:
                args_start = generic.end()
        if self.structure[args_start] != "(":
            return None
        end = self.end(args_start, limit)
        return match[1], list(self.fields(args_start + 1, end)), end + 1

    def chain(self, start, end):
        first = self.call(start, end)
        if first is None:
            return [], start
        name, args, cursor = first
        calls = [(name, args, start, cursor)]
        while (cursor := self.trim(cursor, end)[0]) < end and self.code[cursor] == ".":
            method_start = self.trim(cursor + 1, end)[0]
            method = self.call(method_start, end)
            if method is None:
                break
            name, args, stop = method
            calls.append((name, args, cursor, stop))
            cursor = stop
        return calls, min(cursor, end)

    def text(self, span):
        return self.code[slice(*span)]

    def raw_text(self, span):
        return self.raw[slice(*span)]

    def literal(self, span):
        text = self.text(span)
        return text[1:-1] if re.fullmatch(LITERAL, text) else None

    def property(self, span):
        start, end = span
        match = re.compile(rf"({IDENT})\s*:\s*").match(self.code, start, end)
        return (match[1], (match.end(), end)) if match else (None, span)

    def location(self, start, end):
        return {"path": self.path, "line": self.line(start), "end_line": self.line(end - 1)}

    def unknown(self, table, kind, span):
        table["unparsed"].append({
            "kind": kind, **self.location(*span), "raw": self.raw_text(span),
        })

    def matches(self, pattern):
        for match in pattern.finditer(self.code):
            # The keyword must start in executable code, not in a string/template.
            start = match.start() + len(match[0]) - len(match[0].lstrip())
            if self.structure[start].strip():
                yield match


def members(source, args, *, array=False):
    if array:
        if len(args) != 1:
            return None
        start, end = args[0]
        if not source.code[start:end].startswith("[") or source.end(start, end) != end - 1:
            return None
        args = list(source.fields(start + 1, end - 1))
    names = []
    for span in args:
        match = re.fullmatch(rf"({IDENT})\s*\.\s*({IDENT})", source.text(span))
        if not match:
            return None
        names.append(match.groups())
    return names or None


def local_columns(pairs, parameter, table):
    names = {column["symbol"]: column["name"] for column in table["columns"]}
    if pairs and all(receiver == parameter and key in names for receiver, key in pairs):
        return [names[key] for _, key in pairs]
    return None


def literal_option(source, args, name):
    if len(args) != 1:
        return False, None
    start, end = args[0]
    if source.code[start:end].startswith("{") and source.end(start, end) == end - 1:
        fields = dict(source.property(span) for span in source.object(start, end))
        if None not in fields:
            return True, source.literal(fields[name]) if name in fields else None
    return False, None


def add_fk(table, source, span, columns, target, on_delete, name=None):
    if columns and target and len(columns) == len(target) and len({name for name, _ in target}) == 1:
        table["foreign_keys"].append({
            "columns": columns, "target_symbol": target[0][0],
            "target_columns": [column for _, column in target], "on_delete": on_delete,
            **({"name": name} if name else {}),
            **source.location(*span), "raw": source.raw_text(span),
        })
    else:
        source.unknown(table, "foreign_key", span)


def parse_column(table, source, span):
    symbol, expression = source.property(span)
    calls, end = source.chain(*expression)
    if not symbol or not calls or calls[0][0] not in TYPES or end != expression[1]:
        source.unknown(table, "column", span)
        return
    builder, args, start, stop = calls[0]
    name = source.literal(args[0]) if args else None
    if name is None:
        source.unknown(table, "column", span)
        return
    column = {"symbol": symbol, "name": name, "type": TYPES[builder], "type_declaration": source.raw[start:stop],
              "not_null": False, "default": None, **source.location(*span)}
    if builder == "timestamp" and len(args) > 1:
        options = dict(source.property(option) for option in source.object(*args[1]))
        timezone = source.text(options["withTimezone"]) if "withTimezone" in options else None
        if timezone == "true":
            column["type"] = "timestamp with time zone"
        elif ("withTimezone" in options and timezone != "false") or None in options or not source.text(args[1]).startswith("{"):
            column["type"] = None
            source.unknown(table, "column_type", (start, stop))
    if builder == "vector":
        options = dict(source.property(option) for option in source.object(*args[1])) if len(args) == 2 else {}
        dimensions = source.text(options["dimensions"]) if "dimensions" in options else ""
        if dimensions.isdecimal():
            column["type"] = f"vector({dimensions})"
        else:
            column["type"] = None
            source.unknown(table, "column_type", (start, stop))
    table["columns"].append(column)
    for method, options, start, stop in calls[1:]:
        method_span = (start, stop)
        raw = source.raw_text(method_span)
        location = source.location(*method_span)
        if method in {"notNull", "primaryKey"} and not options:
            column["not_null"] = True
            if method == "primaryKey":
                table["constraints"].append({"kind": "primary_key", "columns": [name], **location, "raw": raw})
        elif method == "array" and not options and column["type"] is not None:
            column["type"] += "[]"
        elif method == "default" and len(options) == 1:
            value = source.text(options[0])
            literal = re.fullmatch(rf"{LITERAL}|true|false|null|-?\d+(?:\.\d+)?", value)
            column["default"] = {"kind": "literal" if literal else "expression", "raw": source.raw_text(options[0])}
        elif method in {"defaultNow", "defaultRandom"} and not options:
            column["default"] = {"kind": "builder", "raw": raw}
        elif method == "generatedAlwaysAsIdentity" and not options:
            column["default"] = {"kind": "identity", "raw": raw}
            column["not_null"] = True
        elif method == "unique" and (not options or len(options) == 1 and source.literal(options[0]) is not None):
            table["constraints"].append({"kind": "unique", "columns": [name], **location, "raw": raw,
                                         "name": source.literal(options[0]) if options else None})
        elif method == "references" and 1 <= len(options) <= 2:
            target = re.fullmatch(rf"\(\s*\)(?:\s*:\s*AnyPgColumn)?\s*=>\s*({IDENT})\s*\.\s*({IDENT})", source.text(options[0]))
            known, on_delete = literal_option(source, options[1:], "onDelete") if len(options) == 2 else (True, None)
            if len(options) == 2 and ("onDelete" in source.text(options[1]) and on_delete is None):
                known = False
            add_fk(table, source, method_span, [name], [target.groups()] if target and known else None, on_delete)
        elif method != "$type":
            source.unknown(table, "column_modifier", method_span)
            if method in {"notNull", "primaryKey"}:
                column["not_null"] = None


def parse_constraints(table, source, span):
    start, end = span
    arrow = re.compile(rf"(?:\(\s*({IDENT})\s*\)|({IDENT}))\s*=>\s*\(?\s*").match(source.code, start, end)
    if not arrow or arrow.end() == end or source.code[arrow.end()] not in "{[":
        source.unknown(table, "table_constraints", span)
        return
    parameter = arrow[1] or arrow[2]
    opening = arrow.end()
    close = source.end(opening, end)
    if source.code[close + 1:end].strip() not in {"", ")"}:
        source.unknown(table, "table_constraints", span)
        return
    for item in source.fields(opening + 1, close):
        expression = source.property(item)[1] if source.code[opening] == "{" else item
        calls, stop = source.chain(*expression)
        if not calls or stop != expression[1]:
            source.unknown(table, "constraint", item)
            continue
        builder, args, *_ = calls[0]
        steps = {name: args for name, args, *_ in calls[1:]}
        row = {**source.location(*item), "raw": source.raw_text(expression)}
        if builder in {"primaryKey", "foreignKey"} and len(args) == 1:
            options = dict(source.property(value) for value in source.object(*args[0]))
            columns = local_columns(members(source, [options["columns"]], array=True), parameter, table) if "columns" in options else None
            if None in options:
                columns = None
            if builder == "foreignKey":
                target = members(source, [options["foreignColumns"]], array=True) if "foreignColumns" in options else None
                if target and all(receiver == parameter for receiver, _ in target):
                    target = [(table["symbol"], name) for _, name in target] if table["symbol"] else None
                delete_args = steps.get("onDelete", [])
                on_delete = source.literal(delete_args[0]) if len(delete_args) == 1 else None
                add_fk(table, source, item, columns, target if "onDelete" not in steps or on_delete else None,
                       on_delete, source.literal(options["name"]) if "name" in options else None)
            elif columns:
                primary_key = dict(row, kind="primary_key", columns=columns)
                if "name" in options and (name := source.literal(options["name"])):
                    primary_key["name"] = name
                table["constraints"].append(primary_key)
                for column in table["columns"]:
                    if column["name"] in columns:
                        column["not_null"] = True
            else:
                source.unknown(table, "primary_key", item)
        elif builder in {"check", "index", "uniqueIndex", "unique"} and args and (name := source.literal(args[0])):
            kind = {"check": "check", "index": "index", "uniqueIndex": "unique_index", "unique": "unique"}[builder]
            row.update(kind=kind, name=name)
            if builder == "check" and len(args) == 2:
                row["expression"] = source.raw_text(args[1])
                row["parameter"] = parameter
            elif builder != "check":
                on = steps.get("on", steps.get("using", [])[1:])
                row["columns"] = local_columns(members(source, on), parameter, table)
                row["keys"] = [source.raw_text(value) for value in on]
                if len(steps.get("where", [])) == 1:
                    row["predicate"] = source.raw_text(steps["where"][0])
            else:
                source.unknown(table, "check", item)
                continue
            table["constraints"].append(row)
        else:
            source.unknown(table, "constraint", item)


def imports(source, *, types=False):
    for match in source.matches(IMPORT):
        if match[1] and not types:
            continue
        target = Path(posixpath.normpath(posixpath.join(posixpath.dirname(source.path), match[3]))).with_suffix(".ts")
        for entry in match[2].split(","):
            binding = re.fullmatch(rf"\s*(type\s+)?({IDENT})(?:\s+as\s+({IDENT}))?\s*", entry)
            if binding and (types or not binding[1]):
                yield binding[3] or binding[2], binding[2], target


NS_IMPORT = re.compile(rf"""\bimport\s+\*\s+as\s+({IDENT})\s+from\s+['"](\.[^'"]+)['"]""")


def namespace_imports(source):
    for match in source.matches(NS_IMPORT):
        target = Path(posixpath.normpath(posixpath.join(posixpath.dirname(source.path), match[2]))).with_suffix(".ts")
        yield match[1], str(target)


def parse_tables(schema_files):
    sources = [Source(path, raw) for path, raw in sorted(schema_files.items())]
    schemas_by_file = {
        Path(source.path): {m[1]: m[2][1:-1] for m in source.matches(SCHEMA)}
        for source in sources
    }
    schemas = sorted({name for definitions in schemas_by_file.values() for name in definitions.values()})
    tables, scopes = {}, {}
    for source in sources:
        definitions = schemas_by_file[Path(source.path)].copy()
        file_imports = list(imports(source))
        scopes[source.path] = file_imports
        for local, exported, target in file_imports:
            if exported in schemas_by_file.get(target, {}):
                definitions[local] = schemas_by_file[target][exported]
        for match in source.matches(TABLE):
            if match[2] not in definitions:
                continue
            opening = match.end()
            close = source.end(opening, len(source.raw))
            args = list(source.fields(opening + 1, close))
            name = source.literal(args[0]) if args else None
            if name is None:
                raise ValueError(f"Table name is dynamic at {source.path}:{source.line(opening)}")
            schema = definitions[match[2]]
            key = f"{schema}.{name}"
            if key in tables:
                raise ValueError(f"Duplicate table {key}")
            table = dict(schema=schema, name=name, symbol=match[1], **source.location(match.start(), close + 1),
                         columns=[], constraints=[], foreign_keys=[], referenced_by=[], migrations=[], unparsed=[], apis=[])
            tables[key] = table
            if len(args) >= 2 and source.code[args[1][0]] == "{" and source.end(args[1][0], args[1][1]) == args[1][1] - 1:
                for span in source.object(*args[1]):
                    parse_column(table, source, span)
            else:
                source.unknown(table, "table_columns", args[1] if len(args) >= 2 else (opening, close + 1))
            if len(args) >= 3:
                parse_constraints(table, source, args[2])
            for span in args[3:]:
                source.unknown(table, "table_argument", span)

    symbols = {(Path(table["path"]), table["symbol"]): key for key, table in tables.items() if table["symbol"]}
    for key, table in tables.items():
        resolved = []
        scope = {local: (target, name) for local, name, target in scopes[table["path"]]}
        for fk in table["foreign_keys"]:
            symbol = fk.pop("target_symbol")
            target_key = symbols.get(scope.get(symbol, (Path(table["path"]), symbol)))
            if target_key:
                names = {column["symbol"]: column["name"] for column in tables[target_key]["columns"]}
                if all(name in names for name in fk["target_columns"]):
                    fk["target_table"] = target_key
                    fk["target_columns"] = [names[name] for name in fk["target_columns"]]
                    resolved.append(fk)
                    continue
            table["unparsed"].append({k: fk[k] for k in ("path", "line", "end_line", "raw")} | {"kind": "foreign_key_target"})
        table["foreign_keys"] = resolved
    tables = dict(sorted(tables.items()))
    rebuild_reverse_references(tables)
    return schemas, tables


def rebuild_reverse_references(tables):
    for table in tables.values():
        table["referenced_by"].clear()
    for key, table in tables.items():
        for fk in table["foreign_keys"]:
            tables[fk["target_table"]]["referenced_by"].append(dict(fk, source_table=key))


SQL_QUOTED = r'"(?:[^"]|"")+"'
SQL_IDENTIFIER = rf'{SQL_QUOTED}|[A-Za-z_][\w$]*'
SQL_QUALIFIED = re.compile(rf"(?<![\w$])({SQL_IDENTIFIER})\s*\.\s*({SQL_IDENTIFIER})(?![\w$])|{SQL_QUOTED}")
SQL_ROUTINE = re.compile(r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE)\b", re.I)
SQL_LANGUAGE = re.compile(r'\bLANGUAGE\s+"?(?:plpgsql|sql)\b"?', re.I)


def sql_names(text):
    for match in SQL_QUALIFIED.finditer(text):
        if match[1] is not None:
            yield ".".join(part[1:-1].replace('""', '"') if part.startswith('"') else part.lower()
                           for part in match.groups())


def migration_mentions(sql):
    """Find qualified names outside comments and data strings, including routine bodies."""
    masked, bodies = _mask_sql(sql)
    yield from sql_names(masked)
    for start, body in bodies.items():
        if sql[start] != "$":
            continue
        left = masked.rfind(";", 0, start) + 1
        right = masked.find(";", start)
        prefix = masked[left:start]
        statement = masked[left:right] if right != -1 else masked[left:]
        do_block = re.fullmatch(r'\s*DO\s*(?:LANGUAGE\s+"?plpgsql"?\s*)?', prefix, re.I)
        routine = SQL_ROUTINE.match(prefix) and SQL_LANGUAGE.search(statement)
        if do_block or routine:
            yield from sql_names(_mask_sql(body)[0])


def view_base_tables(migration_files, tables):
    """Map each view to the one catalog table its CREATE VIEW statement reads, with that statement's location."""
    bases = {}
    for view in extract_views(sorted(migration_files.items()))[0]:
        path, _, line = view["locator"].partition("#L")
        masked, _ = _mask_sql(migration_files[path])
        created = next((match for match in CREATE_VIEW_RE.finditer(masked)
                        if masked.count("\n", 0, match.start()) + 1 == int(line)), None)
        if created is None:
            continue
        reads = {name for name in sql_names(masked[created.end():_statement_end(masked, created.start())])
                 if name in tables}
        if len(reads) == 1:
            bases[f"{view['schema']}.{view['view']}"] = {"table": reads.pop(), "path": path, "line": int(line)}
    return bases


def cross_check(catalog, table_snapshot):
    expected = Counter((row["schema"], row["table"]) for row in table_snapshot["tables"])
    actual = Counter((row["schema"], row["name"]) for row in catalog["tables"].values())
    schemas = {schema for schema, _ in expected}
    if actual != expected or set(catalog["schemas"]) != schemas or sum(expected.values()) != table_snapshot["snapshot"]["entry_count"]:
        raise ValueError(f"pgSchema counts differ from snapshot.py: schemas {len(catalog['schemas'])}/{len(schemas)}, "
                         f"tables {sum(actual.values())}/{sum(expected.values())}, "
                         f"extra {sorted((actual - expected).elements())}, missing {sorted((expected - actual).elements())}")


def read_pinned(repo, revision, path):
    return subprocess.check_output(["git", "-C", str(repo), "show", f"{revision}:{path}"]).decode("utf-8")


def collect(repo, snapshot_dir, revision):
    revision = validate_revision(revision)
    tree = json.loads((snapshot_dir / "git-tree.json").read_text(encoding="utf-8"))
    baseline = json.loads((snapshot_dir / "db-tables.json").read_text(encoding="utf-8"))
    repository = tree["snapshot"]["repository"]
    if any(s["snapshot"]["revision"] != revision or s["snapshot"]["repository"] != repository
           for s in (tree, baseline)):
        raise ValueError("Database collector revision/repository disagrees with the snapshots")
    paths = {entry["path"] for entry in tree["entries"] if not entry.get("is_symlink")}
    schema_pattern = re.compile(rf"{SCHEMA_DIR}/[^/]+\.ts")
    migration_pattern = re.compile(rf"{MIGRATION_DIR}/[^/]+\.sql")
    schemas, tables = parse_tables({path: read_pinned(repo, revision, path)
                                   for path in sorted(paths) if schema_pattern.fullmatch(path)})
    migrations = sorted(path for path in paths if migration_pattern.fullmatch(path))
    migration_files = {path: read_pinned(repo, revision, path) for path in migrations}
    for path, sql in migration_files.items():
        for key in sorted(set(migration_mentions(sql)) & tables.keys()):
            tables[key]["migrations"].append(path)
    apply_migrations(tables, migration_files)
    rebuild_reverse_references(tables)
    views = view_base_tables(migration_files, tables)
    catalog = dict(repository=repository, revision=revision, schemas=schemas, tables=tables, migrations=migrations,
                   views=views)
    cross_check(catalog, baseline)
    routes = json.loads((snapshot_dir / "routes.json").read_text(encoding="utf-8"))
    if routes["snapshot"]["revision"] != revision or routes["snapshot"]["repository"] != repository:
        raise ValueError("Routes snapshot revision/repository disagrees with the database catalog")
    trace_finding_apis(catalog, routes["routes"], {path: read_pinned(repo, revision, path)
                                                for path in sorted(paths) if TRACE_INPUT.fullmatch(path)})
    return catalog


MODULE_ROOT = "apps/platform-api/src/modules/"
FINDINGS_MODULE = MODULE_ROOT + "findings/"
TRACE_INPUT = re.compile(rf"{MODULE_ROOT}(?!.*(?:/__tests__/|\.test\.ts$)).+\.ts")
DATABASE_INPUT = re.compile(rf"(?:{SCHEMA_DIR}/[^/]+\.ts|{MIGRATION_DIR}/[^/]+\.sql)")
FUNCTION = re.compile(rf"(?m)^([ \t]*)(export\s+)?(?:async\s+)?function\s+({IDENT})\s*(?:<[^(\n]+>)?\s*\(")
ARROW_BLOCK = re.compile(
    rf"(?m)^([ \t]*)(export\s+)?const\s+({IDENT})\s*=\s*(?:async\s*)?"
    rf"(?:\([^;\n]*?\)|{IDENT})(?:\s*:\s*[^=\n]+?)?\s*=>\s*\{{"
)
ARROW_EXPR = re.compile(
    rf"(?m)^([ \t]*)(export\s+)?const\s+({IDENT})\s*=\s*(?:async\s*)?"
    rf"(?:\([^;\n]*?\)|{IDENT})(?:\s*:\s*[^=\n]+?)?\s*=>(?!\s*\{{)\s*"
)
REEXPORT = re.compile(r"""\bexport\s*\{([^}]+)\}\s*from\s*['"](\.[^'"]+)['"]""")
SQL_TEMPLATE = re.compile(r"\bsql\s*`((?:\\[\s\S]|[^`\\])*)`")
SQL_OPERATION = re.compile(rf"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+({SQL_NAME})(?![\w$.])", re.I)
DRIZZLE_OPERATION = re.compile(rf"\.(?:from|insert|update|delete|innerJoin|leftJoin|rightJoin|fullJoin)\s*\(\s*({IDENT})\b")
CALL = re.compile(rf"(?<![.\w$])({IDENT})\s*\(")
METHOD_CALL = re.compile(rf"(?<![.\w$])({IDENT})\s*\.\s*({IDENT})\s*\(")
DECLARATION = re.compile(rf"\b(?:const|let|var)\s+({IDENT})\s*=")
TABLE_ALIAS = re.compile(rf"\b(?:const|let|var)\s+({IDENT})\s*=\s*(?:alias\s*\(\s*)?({IDENT})\s*(?:,|;)")
BRACE = re.compile(r"[{}]")


def is_database_input(path):
    # Route registration can move independently of the handlers in the traced modules.
    return bool(path and (DATABASE_INPUT.fullmatch(path)
                          or path.startswith(("apps/platform-api/src/", "packages/sdk/contract-schemas/src/"))
                          and path.endswith(".ts") and "/__tests__/" not in path and not path.endswith(".test.ts")))


@dataclass
class ModuleFunction:
    path: str
    name: str
    span: tuple[int, int]
    location: dict
    exported: bool
    indent: str = ""


def _top_level_semicolon(source, start):
    depth = 0
    for i in range(start, len(source.structure)):
        char = source.structure[i]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif char == ";" and depth == 0:
            return i
    return None


def _function_body_open(source, close_args):
    """Find the opening `{` of a function body after parameter `)`, skipping TS return type annotations."""
    s = source.structure
    n = len(s)
    i = close_args + 1
    while i < n and s[i] in " \t\r\n":
        i += 1
    if i >= n:
        return -1
    if s[i] == "{":
        return i
    if s[i] != ":":
        return -1
    i += 1
    angle = paren = bracket = brace = 0
    prev_sig = ":"
    while i < n:
        ch = s[i]
        if ch == "<":
            angle += 1
        elif ch == ">" and angle > 0:
            # Avoid matching `=>` arrow inside function return type as `>` closing angle
            if i == 0 or s[i - 1] != "=":
                angle -= 1
                prev_sig = ">"
        elif ch == "(":
            paren += 1
            prev_sig = "("
        elif ch == ")":
            paren = max(0, paren - 1)
            prev_sig = ")"
        elif ch == "[":
            bracket += 1
            prev_sig = "["
        elif ch == "]":
            bracket = max(0, bracket - 1)
            prev_sig = "]"
        elif ch == "{":
            if angle == 0 and paren == 0 and bracket == 0 and brace == 0:
                if prev_sig not in (":", "|", "&", "=", ",", "(", "[", "=>"):
                    return i
            brace += 1
            prev_sig = "{"
        elif ch == "}":
            brace = max(0, brace - 1)
            prev_sig = "}"
        elif ch == ";" and angle == 0 and paren == 0 and bracket == 0 and brace == 0:
            return -1
        elif ch == "=" and i + 1 < n and s[i + 1] == ">":
            prev_sig = "=>"
            i += 1
        elif ch not in " \t\r\n":
            prev_sig = ch
        elif source.code[i] not in " \t\r\n":
            prev_sig = "lit"
        i += 1
    return -1


def module_functions(source):
    """Read named functions and arrow functions in executable TypeScript."""
    found = []
    seen_spans = set()
    for match in source.matches(FUNCTION):
        close_args = source.end(match.end() - 1, len(source.raw))
        body_open = _function_body_open(source, close_args)
        if body_open != -1:
            closing = source.end(body_open, len(source.raw))
            span = (body_open + 1, closing)
            if span not in seen_spans:
                seen_spans.add(span)
                found.append(ModuleFunction(source.path, match[3], span,
                                            source.location(match.start(), closing + 1), bool(match[2]), match[1]))
    for match in source.matches(ARROW_BLOCK):
        open_brace = match.end() - 1
        closing = source.end(open_brace, len(source.raw))
        span = (open_brace + 1, closing)
        if span not in seen_spans:
            seen_spans.add(span)
            found.append(ModuleFunction(source.path, match[3], span,
                                        source.location(match.start(), closing + 1), bool(match[2]), match[1]))
    for match in source.matches(ARROW_EXPR):
        semi = _top_level_semicolon(source, match.end())
        if semi is not None:
            span = (match.end(), semi)
            if span not in seen_spans:
                seen_spans.add(span)
                found.append(ModuleFunction(source.path, match[3], span,
                                            source.location(match.start(), semi + 1), bool(match[2]), match[1]))
    found.sort(key=lambda fn: fn.span[0])
    return found


def reexports(source):
    for match in source.matches(REEXPORT):
        target = Path(posixpath.normpath(posixpath.join(posixpath.dirname(source.path), match[2]))).with_suffix(".ts")
        for entry in match[1].split(","):
            if binding := re.fullmatch(rf"\s*(?:type\s+)?({IDENT})(?:\s+as\s+({IDENT}))?\s*", entry):
                yield binding[2] or binding[1], (str(target), binding[1])


def _unwrap_type_name(expr: str) -> str | None:
    expr = expr.strip()
    if m := re.fullmatch(rf"(?:Pick|Omit)\s*<\s*({IDENT})\s*,[\s\S]+>", expr):
        return m[1]
    if m := re.fullmatch(rf"({IDENT})", expr):
        return m[1]
    return None


def scoped_declarations(source):
    """Read `(position, name, scope end)` for each `name = …`; the scope ends where its enclosing block closes."""
    found = []
    scopes = [[]]
    events = [(match.start(), 1, match) for match in BRACE.finditer(source.structure)]
    events += [(match.start(), 0, match) for match in DECLARATION.finditer(source.structure)]
    for _position, is_brace, match in sorted(events, key=lambda event: event[:2]):
        if not is_brace:
            scopes[-1].append(len(found))
            found.append((match.start(), match[1], len(source.raw)))
        elif match[0] == "{":
            scopes.append([])
        elif len(scopes) > 1:
            for index in scopes.pop():
                found[index] = (*found[index][:2], _position)
    return found


def parameter_names(source, function):
    """Identifiers in the top-level parameter groups of a function header, type names included."""
    start = source.newlines[function.location["line"] - 2] + 1 if function.location["line"] > 1 else 0
    header = source.structure[start:function.span[0] - 1]
    names = set()
    opening = header.find("(")
    while opening != -1:
        try:
            close = source.end(start + opening, start + len(header))
        except ValueError:
            break
        names.update(match[1] for match in re.finditer(rf"({IDENT})\??\s*(?=[,:=}}\]]|$)", source.structure[start + opening + 1:close]))
        opening = header.find("(", close + 1 - start)
    return names


class FindingTrace:
    def __init__(self, files, tables, views):
        self.sources = {path: Source(path, raw) for path, raw in files.items()}
        self.functions = {p: list(module_functions(s)) for p, s in self.sources.items()}
        self.imports = {p: {local: (str(target), exported) for local, exported, target in imports(s)}
                        for p, s in self.sources.items()}
        self.type_imports = {p: {local: (str(target), exported) for local, exported, target in imports(s, types=True)}
                             for p, s in self.sources.items()}
        self.namespace_imports = {p: dict(namespace_imports(s)) for p, s in self.sources.items()}
        self.reexports = {p: dict(reexports(s)) for p, s in self.sources.items()}
        self.tables = tables
        self.views = views
        self.table_symbols = {(row["path"], row["symbol"]): key for key, row in tables.items()}
        self.declarations = {p: scoped_declarations(s) for p, s in self.sources.items()}
        self.parameters = {p: [(f.span, parameter_names(s, f)) for f in self.functions[p]]
                           for p, s in self.sources.items()}

    def _imported_table(self, path, ident):
        if symbol := self.imports[path].get(ident):
            return self.table_symbols.get(self.binding(*symbol))
        return None

    def _table_symbol(self, path, ident, position):
        """The catalog table `ident` reads from at `position`, or None when another binding shadows it."""
        source = self.sources[path]
        bindings = [(-neg_start, end) for end, neg_start in sorted(
            (end, -start) for start, name, end in self.declarations[path]
            if name == ident and start < position < end)]
        for (start, end), names in reversed(self.parameters[path]):
            if not start <= position < end:
                continue
            inside = [binding for binding in bindings if start <= binding[0] < end]
            if inside:
                bindings = inside
                break
            if ident in names:
                return None
        if bindings:
            target = TABLE_ALIAS.match(source.structure, bindings[0][0])
            return self._imported_table(path, target[2]) if target else None
        return self._imported_table(path, ident)

    def binding(self, path, name):
        seen = set()
        while (path, name) not in seen and name in self.reexports.get(path, {}):
            seen.add((path, name))
            path, name = self.reexports[path][name]
        return path, name

    def exported_function(self, path, name):
        path, name = self.binding(path, name)
        return next((f for f in self.functions.get(path, ()) if f.name == name and f.exported), None)

    def resolve_call(self, function, name):
        def contains(parent, child):
            return parent.span[0] < child.span[0] <= child.span[1] <= parent.span[1]

        local = [f for f in self.functions[function.path] if f.name == name
                 and all(contains(parent, function) or parent is function
                         for parent in self.functions[function.path] if contains(parent, f))]
        if local:
            return local[0] if len(local) == 1 else None
        if imported := self.imports[function.path].get(name):
            return self.exported_function(*imported)
        return None

    def _resolve_in_file(self, path, name, scope_span=None):
        candidates = [f for f in self.functions.get(path, ()) if f.name == name]
        if scope_span is not None:
            scoped = [f for f in candidates if scope_span[0] <= f.span[0] and f.span[1] <= scope_span[1]]
            if len(scoped) == 1:
                return scoped[0]
        if len(candidates) == 1:
            return candidates[0]
        if imported := self.imports.get(path, {}).get(name):
            return self.exported_function(*imported)
        return None

    def _inline_function(self, path, name, span, start_offset, end_offset):
        source = self.sources[path]
        return ModuleFunction(path, name, span, source.location(start_offset, end_offset), False, "")

    def _returned_callable(self, factory):
        source = self.sources[factory.path]
        match = re.search(rf"(?m)^{re.escape(factory.indent)}  return\s+(?:async\s*)?\([^)]*\)(?:\s*:\s*[^=]+?)?\s*=>\s*\{{",
                          source.structure[slice(*factory.span)])
        if not match:
            return None
        open_brace = factory.span[0] + match.end() - 1
        close = source.end(open_brace, factory.span[1])
        return self._inline_function(factory.path, factory.name, (open_brace + 1, close),
                                     factory.span[0] + match.start(), close + 1)

    def _local_factory_bindings(self, path, span):
        source = self.sources[path]
        bindings = {}
        pattern = re.compile(rf"\bconst\s+({IDENT})\s*=\s*({IDENT})\s*\(")
        for match in pattern.finditer(source.structure, *span):
            var, callee = match.groups()
            if target := self._resolve_in_file(path, callee, span):
                bindings[var] = target
        return bindings

    def _resolve_factory_type(self, service, type_name):
        if service not in self.sources:
            return None
        src = self.sources[service].structure
        alias = re.search(
            rf"\bexport\s+type\s+{re.escape(type_name)}\s*=\s*(?:Omit\s*<\s*)?ReturnType<typeof\s+({IDENT})>",
            src,
        )
        if alias:
            return self.exported_function(service, alias[1])
        return None

    def members(self, factory, seen):
        key = (factory.path, factory.span)
        if key in seen:
            return {}
        source = self.sources[factory.path]
        body_indent = re.escape(factory.indent + "  ")
        matches = list(re.finditer(rf"(?m)^{body_indent}return\s+\{{", source.structure[slice(*factory.span)]))
        if not matches:
            return {}
        returned = matches[-1]
        opening = factory.span[0] + returned.end() - 1
        close = source.end(opening, factory.span[1])
        local_factories = self._local_factory_bindings(factory.path, factory.span)
        methods = {}
        for span in source.fields(opening + 1, close):
            entry = source.text(span)
            if re.fullmatch(IDENT, entry):
                methods[entry] = (method, [factory.location]) if (method := self.resolve_call(factory, entry)) else None
            elif spread := re.fullmatch(rf"\.\.\.({IDENT})\s*\([\s\S]*\)", entry):
                if child := self.resolve_call(factory, spread[1]):
                    for name, result in self.members(child, seen | {key}).items():
                        methods[name] = (result[0], [factory.location, *result[1]]) if result else None
            elif prop_match := re.match(rf"(?:async\s+)?({IDENT})\s*\(", entry):
                name = prop_match[1]
                close_args = source.end(span[0] + prop_match.end() - 1, span[1])
                open_b = _function_body_open(source, close_args)
                if open_b != -1 and open_b < span[1]:
                    close_b = source.end(open_b, span[1])
                    if close_b == span[1] - 1:
                        fn = self._inline_function(factory.path, name, (open_b + 1, close_b), span[0], close_b + 1)
                        methods[name] = (fn, [factory.location])
            elif kv := re.fullmatch(rf"({IDENT})\s*:\s*([\s\S]+)", entry):
                prop, expr = kv.groups()
                expr_start = span[0] + len(source.text(span)) - len(expr)
                if re.fullmatch(IDENT, expr):
                    methods[prop] = (method, [factory.location]) if (method := self.resolve_call(factory, expr)) else None
                elif arrow := re.fullmatch(r"(?:async\s*)?(?:\([^)]*\)|\w+)(?:\s*:\s*[^=]+?)?\s*=>\s*\{[\s\S]*\}", expr):
                    open_b = expr_start + expr.find("{")
                    close_b = source.end(open_b, span[1])
                    fn = self._inline_function(factory.path, prop, (open_b + 1, close_b), expr_start, close_b + 1)
                    methods[prop] = (fn, [factory.location])
                elif arrow_expr := re.fullmatch(r"(?:async\s*)?(?:\([^)]*\)|\w+)(?:\s*:\s*[^=]+?)?\s*=>\s*(?!\{)[\s\S]+", expr):
                    arrow_pos = expr.find("=>")
                    fn = self._inline_function(factory.path, prop, (expr_start + arrow_pos + 2, span[1]), expr_start, span[1])
                    methods[prop] = (fn, [factory.location])
                elif dot := re.fullmatch(rf"({IDENT})\s*\.\s*({IDENT})", expr):
                    obj, mname = dot.groups()
                    if child_factory := local_factories.get(obj):
                        if result := self.members(child_factory, seen | {key}).get(mname):
                            methods[prop] = (result[0], [factory.location, *result[1]])
                elif call_expr := re.fullmatch(rf"({IDENT})\s*\([\s\S]*\)", expr):
                    if child_factory := self.resolve_call(factory, call_expr[1]):
                        if callable_fn := self._returned_callable(child_factory):
                            methods[prop] = (callable_fn, [factory.location, child_factory.location])
        return methods

    def _enclosing_plugin(self, path, span):
        source = self.sources[path]
        best = None
        for fn in self.functions.get(path, ()):
            if fn.span[0] <= span[0] and span[1] <= fn.span[1]:
                if best is None or fn.span[0] > best.span[0]:
                    best = fn
        if best is not None:
            return best.span
        # Fallback for exported const plugin = async (app, opts) => { ... }
        for match in re.finditer(rf"(?m)^(?:export\s+)?const\s+{IDENT}\b[^=]*=\s*(?:async\s*)?\([^)]*\)\s*=>\s*\{{", source.structure):
            open_b = match.end() - 1
            close_b = source.end(open_b, len(source.raw))
            if open_b < span[0] and span[1] <= close_b:
                return (open_b + 1, close_b)
        return (0, len(source.raw))

    def _resolve_type_prop(self, path, prop_name):
        for options in (self.sources.get(path), self.sources.get(str(Path(path).with_name("index.ts")))):
            if options is None:
                continue
            prop = re.search(rf"\b{re.escape(prop_name)}\??\s*:\s*((?:(?:Pick|Omit)\s*<[^>;\n]+>|[^;,\n}}])+)", options.structure)
            type_name = _unwrap_type_name(prop[1]) if prop else None
            imported = self.type_imports[options.path].get(type_name) if type_name else None
            if not imported:
                continue
            service, resolved_type = self.binding(*imported)
            if factory := self._resolve_factory_type(service, resolved_type):
                return factory
        return None

    def _resolve_param_deps(self, path, function):
        """Map `(deps: DepsType)` properties on this or enclosing functions to their service factories."""
        source = self.sources[path]
        deps_props = {}
        enclosing = [f for f in self.functions.get(path, ())
                     if f is function or (f.span[0] <= function.span[0] and function.span[1] <= f.span[1])]
        for fn in enclosing:
            start_idx = source.newlines[fn.location["line"] - 2] + 1 if fn.location["line"] > 1 else 0
            header = source.structure[start_idx:fn.span[0]]
            for p_match in re.finditer(rf"\b({IDENT})\s*:\s*({IDENT})\b", header):
                param_name, type_name = p_match.groups()
                imported = self.type_imports.get(path, {}).get(type_name)
                if imported:
                    iface_path, iface_name = self.binding(*imported)
                else:
                    iface_path, iface_name = path, type_name
                if iface_path not in self.sources:
                    continue
                iface_src = self.sources[iface_path].structure
                iface_match = re.search(rf"\b(?:export\s+)?(?:interface|type)\s+{re.escape(iface_name)}\b(?:\s*=)?\s*\{{", iface_src)
                if not iface_match:
                    continue
                open_b = iface_match.end() - 1
                close_b = self.sources[iface_path].end(open_b, len(iface_src))
                body = iface_src[open_b + 1:close_b]
                for field_m in re.finditer(rf"\b({IDENT})\??\s*:\s*((?:(?:Pick|Omit)\s*<[^>;\n]+>|[^;,\n}}])+)", body):
                    prop_name, prop_type_raw = field_m.groups()
                    prop_type = _unwrap_type_name(prop_type_raw)
                    if not prop_type:
                        continue
                    t_imp = self.type_imports.get(iface_path, {}).get(prop_type)
                    if t_imp:
                        svc_path, svc_type = self.binding(*t_imp)
                    else:
                        svc_path, svc_type = iface_path, prop_type
                    if factory := self._resolve_factory_type(svc_path, svc_type):
                        deps_props[(param_name, prop_name)] = factory
        return deps_props

    def handler_calls(self, path, span):
        source = self.sources[path]
        plugin_span = self._enclosing_plugin(path, span)
        local_factories = self._local_factory_bindings(path, plugin_span)
        opts_aliases = {}
        opts_alias_re = re.compile(rf"\bconst\s+({IDENT})\s*=\s*opts\s*\.\s*({IDENT})\s*;")
        for match in opts_alias_re.finditer(source.structure, *plugin_span):
            opts_aliases[match[1]] = match[2]
        destruct_re = re.compile(r"\bconst\s*\{([^}]+)\}\s*=\s*opts\b")
        for match in destruct_re.finditer(source.structure, *plugin_span):
            for entry in match[1].split(","):
                part = entry.strip()
                if m := re.fullmatch(rf"({IDENT})(?:\s*:\s*({IDENT}))?", part):
                    orig, local = m[1], m[2] or m[1]
                    opts_aliases[local] = orig

        call = re.compile(rf"\b(?:opts\s*\.\s*)?({IDENT})\s*\.\s*({IDENT})\s*\(")
        cb_ref = re.compile(rf"\b({IDENT})\s*\.\s*({IDENT})\s*(?=[,)}}])")
        yielded = set()

        def emit_factory_method(factory, method):
            if result := self.members(factory, set()).get(method):
                fn, chain = result
                sig = (fn.path, fn.span, tuple((c["path"], c["line"]) for c in chain))
                if sig not in yielded:
                    yielded.add(sig)
                    return result
            return None

        for match in call.finditer(source.structure, *span):
            receiver, method = match.groups()
            prop_name = opts_aliases.get(receiver, receiver)
            # 1. Local factory instance inside the route plugin (e.g. `const notices = createPlatformNoticeService(...)`)
            if factory := local_factories.get(receiver):
                if res := emit_factory_method(factory, method):
                    yield res
                continue
            # 2. Options type (`opts.svc.method(...)` or destructured `svc.method(...)`)
            if factory := self._resolve_type_prop(path, prop_name):
                if res := emit_factory_method(factory, method):
                    yield res

        # 2b. Callback references passed into route helpers (`judge(req, prefs.patch)` or `{ read: selectedReadService.ownerDetail }`)
        for match in cb_ref.finditer(source.structure, *span):
            receiver, method = match.groups()
            prop_name = opts_aliases.get(receiver, receiver)
            if factory := (local_factories.get(receiver) or self._resolve_type_prop(path, prop_name)):
                if res := emit_factory_method(factory, method):
                    yield res

        # 3. Direct calls to local factory callables (`const buildSession = createSessionState(...)`) or imported functions
        for match in CALL.finditer(source.structure, *span):
            name = match[1]
            if factory := local_factories.get(name):
                if callable_fn := self._returned_callable(factory):
                    sig = (callable_fn.path, callable_fn.span, ((factory.path, factory.location["line"]),))
                    if sig not in yielded:
                        yielded.add(sig)
                        yield callable_fn, [factory.location]
            elif fn := self._resolve_in_file(path, name, plugin_span):
                if fn.span[0] < span[0] or fn.span[1] > span[1]:
                    sig = (fn.path, fn.span, ())
                    if sig not in yielded:
                        yielded.add(sig)
                        yield fn, []

    def operations_in_span(self, path, span, children=()):
        source = self.sources[path]
        for match in source.matches(SQL_TEMPLATE):
            if not span[0] <= match.start() < span[1] or any(
                start <= match.start() < end for start, end in children
            ):
                continue
            template = match.start(1)

            def replace_table(interpolation):
                if table := self._table_symbol(source.path, interpolation[1], template + interpolation.start(1)):
                    return table
                return interpolation[0]

            expanded = re.sub(rf"\$\{{\s*({IDENT})\s*\}}", replace_table, match[1])
            sql = _mask_sql(expanded)[0]
            for operation in SQL_OPERATION.finditer(sql):
                for raw_key in sql_names(operation[1]):
                    key = self.views.get(raw_key, raw_key)
                    if key in self.tables:
                        yield key, source.location(match.start(), match.end())
        for match in DRIZZLE_OPERATION.finditer(source.structure, *span):
            if any(start <= match.start() < end for start, end in children):
                continue
            if key := self._table_symbol(source.path, match[1], match.start(1)):
                if key in self.tables:
                    yield key, source.location(match.start(), match.end())

    def operations(self, function, children):
        yield from self.operations_in_span(function.path, function.span, children)

    def walk(self, function, seen):
        key = (function.path, function.span)
        if key in seen:
            return
        source = self.sources[function.path]
        children = [f.span for f in self.functions[function.path]
                    if function.span[0] < f.span[0] <= f.span[1] <= function.span[1]]
        yield from ((table, location, []) for table, location in self.operations(function, children))
        local_factories = self._local_factory_bindings(function.path, function.span)
        deps_props = self._resolve_param_deps(function.path, function)
        # Check `deps.svc.method(...)` calls on injected service interfaces
        seen_prop_calls = set()
        prop_call = re.compile(rf"\b({IDENT})\s*\.\s*({IDENT})\s*\.\s*({IDENT})\s*\(")
        for match in prop_call.finditer(source.structure, *function.span):
            if any(start <= match.start() < end for start, end in children):
                continue
            param, prop, method = match.groups()
            if (param, prop, method) in seen_prop_calls:
                continue
            seen_prop_calls.add((param, prop, method))
            if factory := deps_props.get((param, prop)):
                if result := self.members(factory, set()).get(method):
                    callee, factories = result
                    for table, location, chain in self.walk(callee, seen | {key}):
                        yield table, location, [*factories, callee.location, *chain]
        # Check namespace calls (`repo.getItems(...)`) and local factory calls (`audit.record(...)`)
        seen_method_calls = set()
        for match in METHOD_CALL.finditer(source.structure, *function.span):
            if any(start <= match.start() < end for start, end in children):
                continue
            receiver, method = match.groups()
            if (receiver, method) in seen_method_calls:
                continue
            seen_method_calls.add((receiver, method))
            if target_path := self.namespace_imports.get(function.path, {}).get(receiver):
                if callee := self.exported_function(target_path, method):
                    for table, location, chain in self.walk(callee, seen | {key}):
                        yield table, location, [callee.location, *chain]
            elif factory := local_factories.get(receiver):
                if result := self.members(factory, set()).get(method):
                    callee, factories = result
                    for table, location, chain in self.walk(callee, seen | {key}):
                        yield table, location, [*factories, callee.location, *chain]
        for name in dict.fromkeys(match[1] for match in CALL.finditer(source.structure, *function.span)
                                  if not any(start <= match.start() < end for start, end in children)):
            if callee := self.resolve_call(function, name):
                for table, location, chain in self.walk(callee, seen | {key}):
                    yield table, location, [callee.location, *chain]


def trace_finding_apis(catalog, routes, files):
    """Follow registered handlers to explicit table operations within the traced modules."""
    tracer = FindingTrace(files, catalog["tables"],
                          {view: definition["table"] for view, definition in catalog.get("views", {}).items()})
    for route in routes:
        if (source := tracer.sources.get(route["file"])) is None:
            continue
        start, end = route["start_line"], route["end_line"]
        span = (source.newlines[start - 2] + 1 if start > 1 else 0,
                source.newlines[end - 1] if end <= len(source.newlines) else len(source.raw))
        seen = set()
        for key, operation in tracer.operations_in_span(source.path, span):
            identity = (key, operation["path"], operation["line"], operation["end_line"])
            if identity not in seen:
                seen.add(identity)
                catalog["tables"][key]["apis"].append({
                    "method": route["method"], "route": route["path"],
                    "handler": dict(path=route["file"], line=start, end_line=end),
                    "chain": [], "operation": operation,
                })
        for function, factories in tracer.handler_calls(source.path, span):
            for key, operation, chain in tracer.walk(function, set()):
                identity = (key, operation["path"], operation["line"], operation["end_line"])
                if identity not in seen:
                    seen.add(identity)
                    catalog["tables"][key]["apis"].append({
                        "method": route["method"], "route": route["path"],
                        "handler": dict(path=route["file"], line=start, end_line=end),
                        "chain": [*factories, function.location, *chain], "operation": operation,
                    })


def regenerate(repo, snapshots, bundle, out, *, check=False, baseline=None, status="verified", verified_at=None):
    """Validate both output directories before writing generated assets."""
    catalog = collect(repo, snapshots, bundle["revision"])
    outputs = {
        DOC_DIR: render(catalog, bundle, status=status, verified_at=verified_at),
        CATALOG_DIR: {"catalog.json": dump_json(catalog)},
    }
    if baseline is not None or not check:
        root = baseline if baseline is not None else out
        issues = [issue for path, files in outputs.items()
                  for issue in write_or_check(files, root / path, check=False, label="database", preflight=True)]
        if issues:
            raise ValueError("; ".join(issues))
    issues = [issue for path, files in outputs.items()
              for issue in write_or_check(files, out / path, check=check, label="database")]
    if issues:
        raise ValueError("; ".join(issues))
    return catalog


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", type=Path, required=True, help="Local analytics-platform checkout")
    parser.add_argument("--snapshot-dir", type=Path, default=ROOT / "atlas/snapshots/analytics-platform")
    parser.add_argument("--bundle", type=Path, default=ROOT / "atlas/bundles/database.json")
    parser.add_argument("--out-dir", type=Path, default=ROOT, help="Hub root for generated outputs")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
        status, verified_at = page_verification(args.out_dir)
        catalog = regenerate(args.repo_dir, args.snapshot_dir, bundle, args.out_dir, check=args.check,
                             status=status, verified_at=verified_at)
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Database generation failed: {exc}", file=sys.stderr)
        return 1
    result = "verified" if args.check else "generated"
    print(f"Database {result}: {len(catalog['schemas'])} schemas, {len(catalog['tables'])} tables, "
          f"{len(catalog['migrations'])} migrations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
