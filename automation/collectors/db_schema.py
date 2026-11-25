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
from ._sql_views import _mask_sql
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
TS_ATOM = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|'(?:\\[\s\S]|[^'\\])*'|"(?:\\[\s\S]|[^"\\])*"|`(?:\\[\s\S]|[^`\\])*`""")
TYPES = {
    "bigint": "bigint", "boolean": "boolean", "date": "date", "doublePrecision": "double precision",
    "integer": "integer", "jsonb": "jsonb", "smallint": "smallint", "text": "text",
    "uuid": "uuid", "timestamp": "timestamp", "tsvector": "tsvector", "vector": "vector",
}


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
        self.code = TS_ATOM.sub(lambda m: mask(m[0]) if m[0].startswith("/") else m[0], self.raw)
        self.structure = TS_ATOM.sub(lambda m: mask(m[0]), self.raw)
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
            binding = re.fullmatch(rf"\s*({IDENT})(?:\s+as\s+({IDENT}))?\s*", entry)
            if binding:
                yield binding[2] or binding[1], binding[1], target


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
    catalog = dict(repository=repository, revision=revision, schemas=schemas, tables=tables, migrations=migrations)
    cross_check(catalog, baseline)
    routes = json.loads((snapshot_dir / "routes.json").read_text(encoding="utf-8"))
    if routes["snapshot"]["revision"] != revision or routes["snapshot"]["repository"] != repository:
        raise ValueError("Routes snapshot revision/repository disagrees with the database catalog")
    trace_finding_apis(catalog, routes["routes"], {path: read_pinned(repo, revision, path)
                                                for path in sorted(paths) if TRACE_INPUT.fullmatch(path)})
    return catalog


MODULE_ROOT = "apps/platform-api/src/modules/"
FINDINGS_MODULE = MODULE_ROOT + "findings/"
TRACE_INPUT = re.compile(rf"{MODULE_ROOT}(?:findings|surveys|voc|voc-clusters|task-requests)/(?!.*(?:/__tests__/|\.test\.ts$)).+\.ts")
DATABASE_INPUT = re.compile(rf"(?:{SCHEMA_DIR}/[^/]+\.ts|{MIGRATION_DIR}/[^/]+\.sql)")
FUNCTION = re.compile(rf"(?m)^([ \t]*)(export\s+)?(?:async\s+)?function\s+({IDENT})\s*\(")
REEXPORT = re.compile(r"""\bexport\s*\{([^}]+)\}\s*from\s*['"](\.[^'"]+)['"]""")
SQL_TEMPLATE = re.compile(r"\bsql\s*`((?:\\[\s\S]|[^`\\])*)`")
SQL_OPERATION = re.compile(rf"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+({SQL_NAME})(?![\w$.])", re.I)
CALL = re.compile(rf"(?<![.\w$])({IDENT})\s*\(")


def is_database_input(path):
    # Route registration can move independently of the handlers in the five modules.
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


def module_functions(source):
    """Read named functions whose block ends at the declaration indentation."""
    for match in source.matches(FUNCTION):
        close_args = source.end(match.end() - 1, len(source.raw))
        closing = re.compile(rf"(?m)^{match[1]}\}}[ \t]*$").search(source.structure, close_args + 1)
        if closing:
            yield ModuleFunction(source.path, match[3], (close_args + 1, closing.start()),
                                 source.location(match.start(), closing.end()), bool(match[2]))


def reexports(source):
    for match in source.matches(REEXPORT):
        target = Path(posixpath.normpath(posixpath.join(posixpath.dirname(source.path), match[2]))).with_suffix(".ts")
        for entry in match[1].split(","):
            if binding := re.fullmatch(rf"\s*(?:type\s+)?({IDENT})(?:\s+as\s+({IDENT}))?\s*", entry):
                yield binding[2] or binding[1], (str(target), binding[1])


class FindingTrace:
    def __init__(self, files, tables):
        self.sources = {path: Source(path, raw) for path, raw in files.items()}
        self.functions = {p: list(module_functions(s)) for p, s in self.sources.items()}
        self.imports = {p: {local: (str(target), exported) for local, exported, target in imports(s)}
                        for p, s in self.sources.items()}
        self.type_imports = {p: {local: (str(target), exported) for local, exported, target in imports(s, types=True)}
                             for p, s in self.sources.items()}
        self.reexports = {p: dict(reexports(s)) for p, s in self.sources.items()}
        self.tables = tables
        self.table_symbols = {(row["path"], row["symbol"]): key for key, row in tables.items()}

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

    def members(self, factory, seen):
        key = (factory.path, factory.span)
        if key in seen:
            return {}
        source = self.sources[factory.path]
        returned = re.search(r"(?m)^  return\s+\{", source.structure[slice(*factory.span)])
        if not returned:
            return {}
        opening = factory.span[0] + returned.end() - 1
        close = source.end(opening, factory.span[1])
        methods = {}
        for span in source.fields(opening + 1, close):
            entry = source.text(span)
            if re.fullmatch(IDENT, entry):
                methods[entry] = (method, [factory.location]) if (method := self.resolve_call(factory, entry)) else None
            elif spread := re.fullmatch(rf"\.\.\.({IDENT})\s*\([\s\S]*\)", entry):
                if child := self.resolve_call(factory, spread[1]):
                    for name, result in self.members(child, seen | {key}).items():
                        methods[name] = (result[0], [factory.location, *result[1]]) if result else None
        return methods

    def handler_calls(self, path, span):
        source = self.sources[path]
        call = re.compile(rf"\b(?:opts\s*\.\s*)?({IDENT})\s*\.\s*({IDENT})\s*\(")
        for match in call.finditer(source.structure, *span):
            receiver, method = match.groups()
            # VOC's split route plugin imports its typed options via the local barrel.
            for options in (source, self.sources.get(str(Path(path).with_name("index.ts")))):
                if options is None:
                    continue
                prop = re.search(rf"\b{re.escape(receiver)}\??\s*:\s*({IDENT})", options.structure)
                imported = self.type_imports[options.path].get(prop[1]) if prop else None
                if not imported:
                    continue
                service, type_name = self.binding(*imported)
                if service not in self.sources:
                    continue
                alias = re.search(rf"\bexport\s+type\s+{re.escape(type_name)}\s*=\s*ReturnType<typeof\s+({IDENT})>",
                                  self.sources[service].structure)
                if alias and (factory := self.exported_function(service, alias[1])):
                    if result := self.members(factory, set()).get(method):
                        yield result
                    break

    def operations(self, function, children):
        source = self.sources[function.path]
        for match in source.matches(SQL_TEMPLATE):
            if not function.span[0] <= match.start() < function.span[1] or any(
                start <= match.start() < end for start, end in children
            ):
                continue
            def replace_table(interpolation):
                symbol = self.imports[source.path].get(interpolation[1])
                if symbol and (table := self.table_symbols.get(self.binding(*symbol))):
                    return table
                return interpolation[0]

            expanded = re.sub(rf"\$\{{\s*({IDENT})\s*\}}", replace_table, match[1])
            sql = _mask_sql(expanded)[0]
            for operation in SQL_OPERATION.finditer(sql):
                yield from ((key, source.location(match.start(), match.end()))
                            for key in sql_names(operation[1]) if key in self.tables)

    def walk(self, function, seen):
        key = (function.path, function.span)
        if key in seen:
            return
        source = self.sources[function.path]
        children = [f.span for f in self.functions[function.path]
                    if function.span[0] < f.span[0] <= f.span[1] <= function.span[1]]
        yield from ((table, location, []) for table, location in self.operations(function, children))
        for name in dict.fromkeys(match[1] for match in CALL.finditer(source.structure, *function.span)
                                  if not any(start <= match.start() < end for start, end in children)):
            if callee := self.resolve_call(function, name):
                for table, location, chain in self.walk(callee, seen | {key}):
                    yield table, location, [callee.location, *chain]


def trace_finding_apis(catalog, routes, files):
    """Follow registered handlers to explicit table operations within the traced modules."""
    tracer = FindingTrace(files, catalog["tables"])
    for route in routes:
        if (source := tracer.sources.get(route["file"])) is None:
            continue
        start, end = route["start_line"], route["end_line"]
        span = (source.newlines[start - 2] + 1 if start > 1 else 0,
                source.newlines[end - 1] if end <= len(source.newlines) else len(source.raw))
        seen = set()
        for function, factories in tracer.handler_calls(source.path, span):
            for key, operation, chain in tracer.walk(function, set()):
                identity = (key, operation["path"], operation["line"], operation["end_line"])
                if identity not in seen and catalog["tables"][key]["schema"] == "finding":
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
