"""Replay the supported migration DDL over the Drizzle catalog."""

from bisect import bisect_right
import re

from ._sql_views import _mask_sql, _normalize_sql, STATEMENT_BOUNDARY_RE

IDENT = r'(?:"(?:[^"]|"")+"|[A-Za-z_][\w$]*)'
NAME = rf'{IDENT}(?:\s*\.\s*{IDENT})?'
PARTS = re.compile(IDENT)
ALTER = re.compile(rf'ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?P<table>{NAME})\s+(?P<body>.+)', re.I | re.S)
CREATE_TABLE = re.compile(rf'CREATE\s+(?:UNLOGGED\s+|TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<table>{NAME})\s+(?P<body>.+)', re.I | re.S)
ADD = re.compile(rf'ADD\s+CONSTRAINT\s+({IDENT})\s+(.+)', re.I | re.S)
DROP = re.compile(rf'DROP\s+CONSTRAINT\s+(?:IF\s+EXISTS\s+)?({IDENT})(?:\s+(?:CASCADE|RESTRICT))?', re.I)
COLUMN_LIST = rf'{IDENT}(?:\s*,\s*{IDENT})*'
FK = re.compile(rf'FOREIGN\s+KEY\s*\(\s*({COLUMN_LIST})\s*\)\s+REFERENCES\s+({NAME})\s*\(\s*({COLUMN_LIST})\s*\)(.*)', re.I | re.S)
ACTION = r'NO\s+ACTION|RESTRICT|CASCADE|SET\s+NULL|SET\s+DEFAULT'
FK_OPTIONS = re.compile(rf'(?:\s+(?:MATCH\s+(?:FULL|PARTIAL|SIMPLE)|ON\s+(?:UPDATE|DELETE)\s+(?:{ACTION})|(?:NOT\s+)?DEFERRABLE|INITIALLY\s+(?:DEFERRED|IMMEDIATE)|NOT\s+VALID))*', re.I)
UNIQUE = re.compile(rf'UNIQUE(?:\s+NULLS\s+(?:NOT\s+)?DISTINCT)?\s*\(\s*({COLUMN_LIST})\s*\)(?:\s+(?:NOT\s+)?DEFERRABLE)?(?:\s+INITIALLY\s+(?:DEFERRED|IMMEDIATE))?', re.I)
INDEX = re.compile(rf'CREATE\s+(?P<unique>UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?P<optional>IF\s+NOT\s+EXISTS\s+)?(?P<name>{NAME})\s+ON\s+(?:ONLY\s+)?(?P<table>{NAME})\s*(?:USING\s+{IDENT}\s*)?(?P<body>\(.*)', re.I | re.S)
DROP_INDEX = re.compile(rf'DROP\s+INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+EXISTS\s+)?(.+?)(?:\s+(?:CASCADE|RESTRICT))?', re.I | re.S)
INDEX_KINDS = {"index", "unique_index"}
# These commands name the table they modify rather than a table they query.
OTHER_TARGETS = [
    re.compile(pattern, re.I | re.S) for pattern in (
        rf'(?:DROP\s+(?:FOREIGN\s+)?TABLE|TRUNCATE(?:\s+TABLE)?)\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?P<table>{NAME})',
        rf'CREATE\s+(?:CONSTRAINT\s+)?TRIGGER\s+{IDENT}\s+.*?\s+ON\s+(?P<table>{NAME})',
        rf'CREATE\s+POLICY\s+{IDENT}\s+ON\s+(?P<table>{NAME})',
        rf'(?:ALTER|DROP)\s+(?:TRIGGER|POLICY|RULE)\s+(?:IF\s+EXISTS\s+)?{IDENT}\s+ON\s+(?P<table>{NAME})',
        rf'CREATE\s+(?:OR\s+REPLACE\s+)?RULE\s+{IDENT}\s+.*?\s+TO\s+(?P<table>{NAME})',
        rf'COMMENT\s+ON\s+TABLE\s+(?P<table>{NAME})',
        rf'COMMENT\s+ON\s+COLUMN\s+(?P<table>{NAME})\s*\.\s*{IDENT}',
        rf'COMMENT\s+ON\s+CONSTRAINT\s+{IDENT}\s+ON\s+(?P<table>{NAME})',
    )
]


def names(text):
    return [name[1:-1].replace('""', '"') if name.startswith('"') else name.lower()
            for name in PARTS.findall(text)]


def table_key(text, tables):
    parts = names(text)
    if len(parts) == 2:
        key = ".".join(parts)
        return key if key in tables else None
    matches = [key for key, table in tables.items() if table["name"] == parts[0]]
    return matches[0] if len(matches) == 1 else None


def split_top_level(masked):
    depth = 0
    start = 0
    for token in re.finditer(rf'{IDENT}|[(),]', masked):
        char = token[0]
        depth += (char == "(") - (char == ")")
        if char == "," and depth == 0:
            yield start, token.start()
            start = token.end()
    yield start, len(masked)


def paren_end(masked, start):
    depth = 0
    for token in re.finditer(rf'{IDENT}|[()]', masked[start:]):
        depth += (token[0] == "(") - (token[0] == ")")
        if depth == 0:
            return start + token.start()
    return None


def normalize(text):
    return " ".join(text.strip().lower().split())


def column_definition(clause, table):
    match = re.fullmatch(rf'({IDENT})\s+(.+)', clause.strip(), re.S)
    if not match:
        return False
    name = names(match[1])[0]
    col = next((row for row in table["columns"] if row["name"] == name), None)
    if not col or not col["type"]:
        return False
    type_pattern = r"\s+".join(map(re.escape, col["type"].split()))
    if not (data_type := re.match(rf'{type_pattern}(?=\s|$)', match[2], re.I)):
        return False
    suffix = match[2][data_type.end():].strip()
    masked = _mask_sql(suffix)[0]
    primary = re.search(r'\bPRIMARY\s+KEY\b', masked, re.I)
    not_null = re.search(r'\bNOT\s+NULL\b', masked, re.I)
    if primary and not any(row["kind"] == "primary_key" and row["columns"] == [name] for row in table["constraints"]):
        return False
    required = bool(primary or not_null)
    if required != col["not_null"] and (required or not any(
        row["kind"] == "primary_key" and name in row["columns"] for row in table["constraints"]
    )):
        return False
    for modifier in sorted(filter(None, (not_null, primary)), key=lambda m: m.start(), reverse=True):
        suffix = suffix[:modifier.start()] + suffix[modifier.end():]
    suffix = suffix.strip()
    default = col["default"]
    if normalize(suffix) == "generated always as identity":
        return bool(default and default["kind"] == "identity")
    if match := re.fullmatch(r'DEFAULT\s+(.+)', suffix, re.I | re.S):
        return default_matches(match[1], default)
    return not suffix and not default


def default_matches(expression, default):
    if not default:
        return False
    known = {".defaultNow()": "now()", ".defaultRandom()": "gen_random_uuid()"}
    expected = known.get(default["raw"], default["raw"])
    if expected.startswith("sql`") and expected.endswith("`"):
        expected = expected[4:-1]
    # PostgreSQL adds casts to literal defaults. Retain the content and case inside literals.
    cast = r"::[\w ]+(?:\[\])?$"
    if default["kind"] == "literal":
        expression = re.sub(cast, "", expression.strip())
    return _normalize_sql(expression) == _normalize_sql(expected)


def reflected_create_clause(clause, table):
    match = re.fullmatch(rf'(?:(?:CONSTRAINT)\s+({IDENT})\s+)?(PRIMARY\s+KEY|UNIQUE)\s*\(\s*({COLUMN_LIST})\s*\)',
                         clause.strip(), re.I)
    if not match:
        return column_definition(clause, table)
    kind = "unique" if match[2].lower() == "unique" else "primary_key"
    name = names(match[1])[0] if match[1] else None
    return any(row["kind"] == kind and row["columns"] == names(match[3])
               and (not name or name == constraint_name(row, table)) for row in table["constraints"])


def reflected_alter(clause, table):
    if match := re.fullmatch(r'ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(.+)', clause, re.I | re.S):
        return column_definition(match[1], table)
    match = re.fullmatch(rf'ALTER\s+(?:COLUMN\s+)?({IDENT})\s+(.+)', clause, re.I | re.S)
    if not match:
        return False
    col = next((row for row in table["columns"] if row["name"] == names(match[1])[0]), None)
    if not col:
        return False
    action = normalize(match[2])
    if action in {"set not null", "drop not null"}:
        return col["not_null"] is (action == "set not null")
    if action == "drop default":
        return col["default"] is None
    if action.startswith("set default "):
        return default_matches(re.split(r'\bdefault\s+', match[2], maxsplit=1, flags=re.I)[1], col["default"])
    return action == f'type {col["type"]}' or action == f'set data type {col["type"]}'


def fk_name(fk, table):
    return fk.get("name") or "_".join([table["name"], *fk["columns"], fk["target_table"].rsplit(".", 1)[1],
                                       *fk["target_columns"], "fk"])


def constraint_name(row, table):
    if row.get("name"):
        return row["name"]
    if row["kind"] == "unique":
        return f'{table["name"]}_{"_".join(row["columns"])}_unique'
    if row["kind"] == "primary_key":
        if row["raw"].startswith("primaryKey("):
            return f'{table["name"]}_{"_".join(row["columns"])}_pk'
        return f'{table["name"]}_pkey'
    return None


def drop_constraint(table, name):
    table["constraints"] = [row for row in table["constraints"]
                            if row["kind"] in INDEX_KINDS or constraint_name(row, table) != name]
    table["foreign_keys"] = [fk for fk in table["foreign_keys"] if fk_name(fk, table) != name]


def add_constraint(table, name, clause, tables, fact):
    masked = _mask_sql(clause)[0].strip()
    if match := FK.fullmatch(masked):
        columns, target, target_columns, options = match.groups()
        target = table_key(target, tables)
        columns, target_columns = names(columns), names(target_columns)
        if not target or len(columns) != len(target_columns) or not FK_OPTIONS.fullmatch(options):
            return False
        delete = re.search(rf'\bON\s+DELETE\s+({ACTION})', options, re.I)
        on_delete = normalize(delete[1]) if delete else None
        drop_constraint(table, name)
        # An unnamed Drizzle declaration can describe the same constraint.
        table["foreign_keys"] = [
            fk for fk in table["foreign_keys"] if not (
                not fk.get("name") and fk["columns"] == columns and fk["target_table"] == target
                and fk["target_columns"] == target_columns
            )
        ]
        table["foreign_keys"].append(dict(fact, name=name, columns=columns, target_table=target,
                                          target_columns=target_columns, on_delete=on_delete))
        return True
    if match := UNIQUE.fullmatch(masked):
        columns = names(match[1])
        table["constraints"] = [row for row in table["constraints"] if not (
            row["kind"] == "unique" and not row.get("name") and row["columns"] == columns
        )]
        row = dict(kind="unique", columns=columns)
    elif (match := re.match(r'CHECK\s*\(', masked, re.I)) and (
        close := paren_end(masked, match.end() - 1)
    ) is not None and re.fullmatch(r'(?:\s+NO\s+INHERIT)?(?:\s+NOT\s+VALID)?', masked[close + 1:], re.I):
        row = dict(kind="check", expression=clause[match.end():close])
    else:
        return False
    drop_constraint(table, name)
    table["constraints"].append(dict(fact, name=name, **row))
    return True


def replace_index(table, match, raw, fact, created):
    start = match.start("body")
    close = paren_end(match.string, start)
    if close is None:
        return False
    index_name = names(match["name"])[-1]
    identity = (table["schema"], index_name)
    if match["optional"] and identity in created:
        return True
    created.add(identity)
    body = match.string[start + 1:close]
    keys = [raw[start + 1 + a:start + 1 + b].strip() for a, b in split_top_level(body)]
    columns = [names(key)[0] for key in keys if re.fullmatch(IDENT, key)]
    table["constraints"] = [row for row in table["constraints"]
                            if row["kind"] not in INDEX_KINDS or row.get("name") != index_name]
    row = dict(fact, name=index_name, kind="unique_index" if match["unique"] else "index",
               keys=keys, columns=columns if len(columns) == len(keys) else None)
    if where := re.search(r'\bWHERE\s+', match.string[close + 1:], re.I):
        row["predicate"] = raw[close + 1 + where.end():].strip().removesuffix(";").rstrip()
    table["constraints"].append(row)
    return True


def remove_indexes(clause, tables, created):
    for left, right in split_top_level(clause):
        identifier = clause[left:right].strip()
        if not re.fullmatch(NAME, identifier):
            continue
        parts = names(identifier)
        matches = [(table, row) for table in tables.values() for row in table["constraints"]
                   if row["kind"] in INDEX_KINDS and row.get("name") == parts[-1]
                   and (len(parts) == 1 or table["schema"] == parts[0])]
        if len(matches) == 1:
            table, row = matches[0]
            table["constraints"].remove(row)
            created.discard((table["schema"], row["name"]))


def statements(sql):
    masked, bodies = _mask_sql(sql)
    start = 0
    for end in [m.end() for m in STATEMENT_BOUNDARY_RE.finditer(masked) if m[0] == ";"] + [len(sql)]:
        span = masked[start:end]
        if span.strip().strip(";").strip():
            offset = start + len(span) - len(span.lstrip())
            # Find the exact trailing boundary in raw SQL, including literal values.
            yield offset, sql[offset:end].rstrip(), masked[offset:end].rstrip().removesuffix(";"), bodies
        start = end


def apply_migrations(tables, migrations):
    created = set()
    for path, sql in sorted(migrations.items()):
        newlines = [m.start() for m in re.finditer("\n", sql)]
        for start, raw, statement, bodies in statements(sql):
            def fact(offset, raw):
                first = bisect_right(newlines, offset - 1) + 1
                return dict(path=path, line=first, end_line=first + raw.count("\n"), raw=raw)

            def unresolved(key, offset, excerpt):
                tables[key]["unparsed"].append(dict(fact(offset, excerpt), kind="migration_ddl"))

            if match := DROP_INDEX.fullmatch(statement):
                remove_indexes(match[1], tables, created)
                continue
            if match := INDEX.fullmatch(statement):
                if key := table_key(match["table"], tables):
                    if not replace_index(tables[key], match, raw, fact(start, raw), created):
                        unresolved(key, start, raw)
                continue
            if match := ALTER.fullmatch(statement):
                if not (key := table_key(match["table"], tables)):
                    continue
                table = tables[key]
                body_start = match.start("body")
                understood = True
                for left, right in split_top_level(match["body"]):
                    clause = raw[body_start + left:body_start + right].strip().removesuffix(";").rstrip()
                    if drop := DROP.fullmatch(clause):
                        drop_constraint(table, names(drop[1])[0])
                    elif add := ADD.fullmatch(clause):
                        understood &= add_constraint(table, names(add[1])[0], add[2], tables, fact(start, raw))
                    else:
                        understood &= reflected_alter(clause, table)
                if not understood:
                    unresolved(key, start, raw)
                continue
            if match := CREATE_TABLE.fullmatch(statement):
                if not (key := table_key(match["table"], tables)):
                    continue
                body_start = match.start("body")
                close = paren_end(statement, body_start) if statement[body_start] == "(" else None
                if close is not None and not statement[close + 1:].strip():
                    clauses = split_top_level(statement[body_start + 1:close])
                    if all(reflected_create_clause(raw[body_start + 1 + a:body_start + 1 + b], tables[key])
                           for a, b in clauses):
                        continue
                unresolved(key, start, raw)
                continue
            for pattern in OTHER_TARGETS:
                if (match := pattern.match(statement)) and (key := table_key(match["table"], tables)):
                    unresolved(key, start, raw)
                    break
            if re.match(r'DO\b', statement, re.I):
                for offset, body in bodies.items():
                    if start <= offset < start + len(raw) and sql[offset] == "$":
                        # Conditional or dynamic DDL cannot safely be replayed.
                        body_start = offset + sql[offset:].index("$", 1) + 1
                        ddl = re.compile(r'\b(?:ALTER|CREATE|DROP|COMMENT)\s+', re.I)
                        for inner, excerpt, masked, _ in statements(body):
                            if command := ddl.search(masked):
                                for pattern in (ALTER, INDEX, CREATE_TABLE, *OTHER_TARGETS):
                                    if (match := pattern.match(masked, command.start())) and (
                                        key := table_key(match["table"], tables)
                                    ):
                                        unresolved(key, body_start + inner + command.start(), excerpt[command.start():])
                                        break
