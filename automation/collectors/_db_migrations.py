"""Replay supported top-level migration DDL over the Drizzle catalog.

Procedural DDL with explicit targets is recorded as unresolved. Computed
EXECUTE targets cannot be assigned to a table.
"""

from bisect import bisect_right
from collections import defaultdict
import re

from ._sql_views import DOLLAR_TAG_RE, _is_plpgsql, _mask_sql, _normalize_sql, STATEMENT_BOUNDARY_RE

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


COLUMN = re.compile(rf'(?P<name>{IDENT})\s+(?P<definition>.+)', re.S)
ALTER_COLUMN = re.compile(rf'ALTER\s+(?:COLUMN\s+)?({IDENT})\s+(.+)', re.I | re.S)
ADD_COLUMN = re.compile(r'ADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?', re.I)
NAMED_CONSTRAINT = re.compile(rf'CONSTRAINT\s+({IDENT})\s+(.+)', re.I | re.S)
INLINE_FK = re.compile(rf'REFERENCES\s+({NAME})\s*\(\s*({COLUMN_LIST})\s*\)(.*)', re.I | re.S)
COLUMN_MODIFIER = re.compile(rf'\b(?:NOT\s+NULL|PRIMARY\s+KEY)\b|{IDENT}|[()]', re.I)
COMMAND = re.compile(rf'{IDENT}|[^\s]', re.I)
TYPE_ALIASES = {"timestamp with time zone": "timestamptz", "timestamp": "timestamp without time zone"}
VARCHAR = r"(?:varchar|character\s+varying)(?:\s*\(\s*([0-9]+)\s*\))?"


def matched_type(expected, definition):
    if varchar := re.fullmatch(VARCHAR, expected, re.I):
        declared = re.match(rf"{VARCHAR}(?!\s*\()(?=\s|$)", definition, re.I)
        if declared and (declared[1] == varchar[1] or
                         declared[1] and varchar[1] and declared[1].lstrip("0") == varchar[1].lstrip("0")):
            return declared
        return None
    types = [expected]
    if alias := TYPE_ALIASES.get(expected):
        types.append(alias)
    pattern = "|".join(r"\s+".join(map(re.escape, kind.split())) for kind in reversed(types))
    return re.match(rf"(?:{pattern})(?=\s|$)", definition, re.I)


def top_level_tokens(masked, pattern):
    depth = 0
    for token in pattern.finditer(masked):
        if depth == 0:
            yield token
        depth += (token[0] == "(") - (token[0] == ")")


def column_definition(clause, table, *, creating):
    """Return the column and the definition facets absent from the current catalog."""
    match = COLUMN.fullmatch(clause)
    if not match:
        return None, {"definition"}
    name = names(match["name"])[0]
    col = next((row for row in table["columns"] if row["name"] == name), None)
    if not col or not col["type"]:
        return name, {"definition"}
    if not (data_type := matched_type(col["type"], match["definition"])):
        return name, {"definition"}
    suffix = match["definition"][data_type.end():].strip()
    masked = _mask_sql(suffix)[0]
    modifiers = list(top_level_tokens(masked, COLUMN_MODIFIER))
    primary = [m for m in modifiers if normalize(m[0]) == "primary key"]
    not_null = [m for m in modifiers if normalize(m[0]) == "not null"]
    primary_keys = [row["columns"] for row in table["constraints"] if row["kind"] == "primary_key"]
    gaps = set()
    if primary and [name] not in primary_keys:
        gaps.add("definition")
    # A table-level primary key establishes NOT NULL even when the column has no modifier.
    identity = normalize(suffix) == "generated always as identity"
    required = bool(primary or not_null or identity or (creating and any(name in columns for columns in primary_keys)))
    if required != col["not_null"]:
        gaps.add("nullability")
    for modifier in sorted(primary + not_null, key=lambda m: m.start(), reverse=True):
        suffix = suffix[:modifier.start()] + suffix[modifier.end():]
    suffix = suffix.strip()
    default = col["default"]
    if identity:
        if not (default and default["kind"] == "identity"):
            gaps.add("default")
    elif match := re.fullmatch(r'DEFAULT\s+(.+)', suffix, re.I | re.S):
        if not default_matches(match[1], default):
            gaps.add("default")
    elif suffix:
        gaps.add("definition")
    elif default:
        gaps.add("default")
    return name, gaps


def inline_foreign_key(column, fk_clause, table, tables):
    match = INLINE_FK.fullmatch(fk_clause)
    if not match:
        return False
    target, target_columns, options = match.groups()
    # Current Drizzle facts expose ON DELETE. Compare only SQL options we can establish.
    delete = re.fullmatch(rf'\s+ON\s+DELETE\s+({ACTION})\s*', options, re.I)
    if options.strip() and not delete:
        return False
    on_delete = normalize(delete[1]) if delete else "no action"
    target_key = table_key(target, tables)
    return any(fk["columns"] == [column] and fk["target_table"] == target_key
               and fk["target_columns"] == names(target_columns)
               and (fk["on_delete"] or "no action") == on_delete
               for fk in table["foreign_keys"])


def check_tokens(expression, table, parameter=None):
    """Compare literal SQL tokens and simple local Drizzle column substitutions."""
    expression = expression.strip()
    if expression.startswith("sql`") and expression.endswith("`"):
        symbols = {row["symbol"]: row["name"] for row in table["columns"]}
        expression = expression[4:-1]
        if parameter:
            expression = re.sub(rf'\$\{{\s*{re.escape(parameter)}\.(\w+)\s*\}}',
                                lambda m: '"' + symbols[m[1]].replace('"', '""') + '"' if m[1] in symbols else m[0],
                                expression)
        if "${" in expression:
            return None
    literals = {}
    masked, _ = _mask_sql(expression, literal_ends=literals)
    tokens = []
    columns = {row["name"] for row in table["columns"]}
    local_names = columns | {table["schema"], table["name"]}
    pos = 0
    while pos < len(masked):
        if pos in literals:
            end = literals[pos]
            value = expression[pos:end]
            identifier = names(value)[0] if value.startswith('"') else None
            tokens.append(identifier if identifier in local_names else value)
        elif masked[pos].isspace():
            end = pos + 1
        else:
            token = re.match(rf'{IDENT}|\d+(?:\.\d+)?|<>|>=|<=|!=|::|.', masked[pos:])
            end = pos + token.end()
            tokens.append(token[0].lower())
        pos = end
    prefix = [table["schema"], ".", table["name"], "."]
    local = []
    pos = 0
    while pos < len(tokens):
        if tokens[pos:pos + 4] == prefix and pos + 4 < len(tokens) and tokens[pos + 4] in columns:
            pos += 4
        local.append(tokens[pos])
        pos += 1
    while local and local[0] == "(":
        depth = 0
        for i, token in enumerate(local):
            depth += (token == "(") - (token == ")")
            if depth == 0:
                break
        if i != len(local) - 1 or depth:
            break
        local = local[1:-1]
    return local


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


def reflected_table_constraint(clause, table):
    named = NAMED_CONSTRAINT.fullmatch(clause)
    name = names(named[1])[0] if named else None
    constraint = named[2] if named else clause
    if named and (expression := check_expression(_mask_sql(constraint)[0].rstrip(), constraint, options=False)) is not None:
        expected = check_tokens(expression, table)
        reflected = expected is not None and any(
            row["kind"] == "check" and row["name"] == name
            and check_tokens(row["expression"], table, row.get("parameter")) == expected
            and not re.search(r'\b(?:NOT\s+VALID|NO\s+INHERIT)\s*$', row["raw"], re.I)
            for row in table["constraints"]
        )
        return reflected, name

    match = re.fullmatch(
        rf'(PRIMARY\s+KEY|UNIQUE)(?:\s+NULLS\s+(?P<nulls>NOT\s+)?DISTINCT)?\s*\(\s*({COLUMN_LIST})\s*\)',
        constraint, re.I,
    )
    if not match:
        return False, name
    kind = "unique" if normalize(match[1]) == "unique" else "primary_key"
    reflected = any(row["kind"] == kind and row["columns"] == names(match[3])
                    and bool(match["nulls"]) == bool(re.search(r'\.nullsNotDistinct\(\)|\bNULLS\s+NOT\s+DISTINCT\b',
                                                             row["raw"], re.I))
                    and (not name or name == constraint_name(row, table)) for row in table["constraints"])
    return reflected, name


def column_change(clause):
    match = ALTER_COLUMN.fullmatch(clause)
    if not match:
        return None
    name, action = names(match[1])[0], normalize(match[2])
    if action in {"set not null", "drop not null"}:
        return name, "nullability", action == "set not null"
    if action == "drop default":
        return name, "default", None
    if action.startswith("set default "):
        return name, "default", re.split(r'\bdefault\s+', match[2], maxsplit=1, flags=re.I)[1]
    return None


def reflected_alter(clause, table, change):
    if change:
        name, facet, value = change
        col = next((row for row in table["columns"] if row["name"] == name), None)
        if not col:
            return False
        if facet == "nullability" or value is None:
            return col["not_null" if facet == "nullability" else facet] is value
        return default_matches(value, col["default"])
    if match := ALTER_COLUMN.fullmatch(clause):
        action = normalize(match[2])
        return any(row["name"] == names(match[1])[0] and
                   action in {f'type {row["type"]}', f'set data type {row["type"]}'} for row in table["columns"])
    return False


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


def check_expression(masked, raw, *, options=True):
    match = re.match(r'CHECK\s*\(', masked, re.I)
    if match and (close := paren_end(masked, match.end() - 1)) is not None:
        suffix = masked[close + 1:].strip()
        if not suffix or (options and re.fullmatch(r'(?:NO\s+INHERIT)?(?:\s*NOT\s+VALID)?', suffix, re.I)):
            return raw[match.end():close]
    return None


def add_constraint(table, name, masked, clause, tables, fact):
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
    elif (expression := check_expression(masked, clause)) is not None:
        row = dict(kind="check", expression=expression)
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


def index_owners(clause, tables):
    for left, right in split_top_level(clause):
        identifier = clause[left:right].strip()
        if not re.fullmatch(NAME, identifier):
            continue
        parts = names(identifier)
        matches = [(key, table, row) for key, table in tables.items() for row in table["constraints"]
                   if row["kind"] in INDEX_KINDS and row.get("name") == parts[-1]
                   and (len(parts) == 1 or table["schema"] == parts[0])]
        if len(matches) == 1:
            yield matches[0]


def statements(sql):
    masked, bodies = _mask_sql(sql)
    start = 0
    for end in [m.end() for m in STATEMENT_BOUNDARY_RE.finditer(masked) if m[0] == ";"] + [len(sql)]:
        span = masked[start:end]
        if span.strip().strip(";").strip():
            offset = start + len(span) - len(span.lstrip())
            # Use the raw boundary so a trailing literal stays inside the masked span.
            raw = sql[offset:end].rstrip()
            stop = offset + len(raw) - raw.endswith(";")
            yield offset, raw, masked[offset:stop], bodies
        start = end


DDL_COMMANDS = {"alter", "create", "drop", "comment", "truncate"}
TABLE_DDL = (ALTER, INDEX, CREATE_TABLE, *OTHER_TARGETS)
ESCAPE = re.compile(r'\\(?:[0-7]{1,3}|x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|[\s\S])')


def literal_source(raw, start, end):
    """Decode one SQL literal and map decoded offsets back to its exact source."""
    if tag := DOLLAR_TAG_RE.match(raw, start):
        return raw[tag.end():end - len(tag[0])], range(tag.end(), end - len(tag[0]) + 1)
    escaped = start > 0 and raw[start - 1] in "eE" and not re.search(r'[\w$]$', raw[:start - 1])
    text, offsets = [], []
    pos = start + 1
    while pos < end - 1:
        offsets.append(pos)
        value = raw[pos]
        pos += 1
        if value == "'":
            pos += 1  # Doubled quote.
        elif value == "\\" and escaped and (escape := ESCAPE.match(raw, pos - 1)):
            pos = escape.end()
            code = escape[0][1:]
            if code[0] in "01234567" or len(code) > 1:
                base = 8 if code[0] in "01234567" else 16
                digits = code if base == 8 else code[1:]
                try:
                    value = chr(int(digits, base))
                except ValueError:
                    return "", [start]
            else:
                value = dict(b="\b", f="\f", n="\n", r="\r", t="\t").get(code, code)
        text.append(value)
    offsets.append(end - 1)
    return "".join(text), offsets


def procedural_targets(masked, tables):
    if drop := DROP_INDEX.fullmatch(masked):
        return list(dict.fromkeys(key for key, _, _ in index_owners(drop[1], tables)))
    for pattern in TABLE_DDL:
        if match := pattern.match(masked):
            if key := table_key(match["table"], tables):
                return [key]
    return []


def procedural_ddl(raw, tables):
    ends = {}
    masked, bodies = _mask_sql(raw, literal_ends=ends)
    body = next(iter(bodies), None)
    if body is None:
        return
    prefix = masked[2:body]
    suffix = masked[ends[body]:].rstrip().removesuffix(";")
    if not _is_plpgsql(prefix.rstrip().removesuffix("E").removesuffix("e"), suffix):
        return
    text, offsets = literal_source(raw, body, ends[body])
    for start, excerpt, statement, _ in statements(text):
        for token in COMMAND.finditer(statement):
            command = token[0].lower()
            if command in DDL_COMMANDS:
                keys = procedural_targets(statement[token.start():], tables)
            elif command == "execute":
                # A computed target cannot be assigned to a table. Accept one literal
                # SQL statement, with optional PL/pgSQL INTO / USING arguments.
                limit = {}
                sql, literals = _mask_sql(excerpt, literal_ends=limit)
                literal = next((pos for pos in literals if pos >= token.end()), None)
                if literal is None or not re.fullmatch(r'\s*[eE]?', sql[token.end():literal]):
                    break
                tail = sql[limit[literal]:].strip().removesuffix(";").strip()
                if tail and not re.match(r'(?:INTO|USING)\b', tail, re.I):
                    break
                ddl, _ = literal_source(excerpt, literal, limit[literal])
                commands = list(statements(ddl))
                keys = procedural_targets(commands[0][2], tables) if len(commands) == 1 else []
            else:
                continue
            if keys:
                first = offsets[start + token.start()]
                last = offsets[start + len(excerpt)]
                for key in keys:
                    yield key, first, raw[first:last]
                break
            if command == "execute":
                break


def source_clause(raw, left, right):
    span = raw[left:right]
    return left + len(span) - len(span.lstrip()), span.strip()


ACTIVE = "이 SQL 절의 변경 내용을 현재 테이블 구조에서 확인할 수 없습니다."
DOCUMENTED = "현재 테이블 정의에 같은 내용이 있습니다."
HISTORICAL = "이후 마이그레이션에서 이 정의를 변경하거나 제거했습니다."
PROCEDURAL = "프로시저 안에서 실행되는 DDL로, 실행 여부를 확인할 수 없습니다."


def migration_entry(location, status, reason):
    return dict(location, kind="migration_ddl", status=status, reason=reason)


def table_ddl_reason(statement):
    if re.match(r'CREATE\s+CONSTRAINT\s+TRIGGER\b', statement, re.I):
        return "제약 트리거의 실행 조건과 호출 함수는 테이블 정의에 표시되지 않습니다."
    if re.match(r'CREATE\s+TRIGGER\b', statement, re.I):
        return "트리거의 실행 조건과 호출 함수는 테이블 정의에 표시되지 않습니다."
    if re.match(r'COMMENT\s+ON\b', statement, re.I):
        return "SQL에서 객체에 붙인 설명은 테이블 정의에 표시되지 않습니다."
    return ACTIVE


def reflect_definition(table, tables, fact, order, column_changes, constraint_changes, add_column):
    raw = fact["raw"]
    preserved = _mask_sql(raw, preserve_strings=True)[0]
    clause_start = len(preserved) - len(preserved.lstrip())
    clause = preserved[clause_start:].rstrip()
    if add_column:
        prefix = ADD_COLUMN.match(clause).end()
        clause_start += prefix
        clause = clause[prefix:]
    elif re.match(r'(?:CONSTRAINT|PRIMARY\s+KEY|UNIQUE|CHECK|FOREIGN\s+KEY|EXCLUDE)\b', clause, re.I):
        reflected, name = reflected_table_constraint(clause, table)
        if reflected:
            if name and re.search(r'\b(?:CHECK|NULLS\s+NOT\s+DISTINCT)\b', clause, re.I):
                return [migration_entry(fact, "documented", DOCUMENTED)]
            return []
        if name and constraint_changes.get(name, -1) > order:
            return [migration_entry(fact, "historical", HISTORICAL)]
        return [migration_entry(fact, "active", ACTIVE)]

    # A REFERENCES clause can be known even when another part of the same column differs.
    masked = _mask_sql(clause)[0]
    reference = next((token for token in top_level_tokens(masked, COMMAND) if token[0].lower() == "references"), None)
    left = clause[:reference.start()].rstrip() if reference else clause
    column, gaps = column_definition(left, table, creating=not add_column)
    if not reference:
        return column_entries(fact, column, gaps, order, column_changes)
    reference_clause = clause[reference.start():]
    reflected_fk = inline_foreign_key(column, reference_clause, table, tables)
    if not gaps and reflected_fk:
        return [migration_entry(fact, "documented", DOCUMENTED)]
    split = clause_start + reference.start()
    base = raw[:split].rstrip()
    base_fact = dict(fact, raw=base, end_line=fact["line"] + base.count("\n"))
    line = fact["line"] + raw[:split].count("\n")
    ref_fact = dict(fact, raw=raw[split:], line=line)
    entries = column_entries(base_fact, column, gaps, order, column_changes)
    if reflected_fk:
        entries.append(migration_entry(ref_fact, "documented", DOCUMENTED))
    else:
        entries.append(migration_entry(ref_fact, "active", "수집한 외래 키에서 이 참조 정의를 확인할 수 없습니다."))
    return entries


def column_entries(fact, column, gaps, order, changes):
    if not gaps:
        return []
    if all(changes.get((column, facet), -1) > order for facet in gaps):
        return [migration_entry(fact, "historical", HISTORICAL)]
    return [migration_entry(fact, "active", "열의 SQL 정의 중 현재 열 정보와 대조하지 못한 내용이 있습니다.")]


def apply_migrations(tables, migrations):
    created = set()
    pending = []
    column_changes = defaultdict(dict)
    constraint_changes = defaultdict(dict)
    for path, sql in sorted(migrations.items()):
        newlines = [m.start() for m in re.finditer("\n", sql)]
        for start, raw, statement, _ in statements(sql):
            def fact(offset, excerpt):
                first = bisect_right(newlines, offset - 1) + 1
                return dict(path=path, line=first, end_line=first + excerpt.count("\n"), raw=excerpt)

            def unresolved(key, offset, excerpt, reason=ACTIVE):
                pending.append((key, fact(offset, excerpt), "active", reason))

            if match := DROP_INDEX.fullmatch(statement):
                for _, table, row in index_owners(match[1], tables):
                    table["constraints"].remove(row)
                    created.discard((table["schema"], row["name"]))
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
                clauses = list(split_top_level(match["body"]))
                for left, right in clauses:
                    left, excerpt = source_clause(raw, body_start + left, body_start + right)
                    masked = _mask_sql(excerpt)[0]
                    trim = len(masked) - len(masked.lstrip())
                    command = masked[trim:].rstrip()
                    location = fact(start + left, excerpt)
                    if drop := DROP.fullmatch(command):
                        name = names(drop[1])[0]
                        drop_constraint(table, name)
                        constraint_changes[key][name] = len(pending)
                    elif (add := ADD.fullmatch(command)) and add_constraint(
                        table, names(add[1])[0], add[2], excerpt[trim + add.start(2):], tables,
                        fact(start, raw) if len(clauses) == 1 else location,
                    ):
                        constraint_changes[key][names(add[1])[0]] = len(pending)
                    elif not add and ADD_COLUMN.match(command):
                        pending.append((key, location, "add_column", None))
                    else:
                        clean = _mask_sql(excerpt, preserve_strings=True)[0].strip()
                        change = column_change(clean)
                        if change:
                            column_changes[key][change[:2]] = len(pending)
                        if len(clauses) == 1 and not ALTER_COLUMN.fullmatch(clean):
                            location = fact(start, raw)
                        pending.append((key, location, "alter", change))
                continue
            if match := CREATE_TABLE.fullmatch(statement):
                if not (key := table_key(match["table"], tables)):
                    continue
                body_start = match.start("body")
                close = paren_end(statement, body_start) if statement[body_start] == "(" else None
                if close is None:
                    unresolved(key, start, raw)
                    continue
                for a, b in split_top_level(statement[body_start + 1:close]):
                    left, clause = source_clause(raw, body_start + 1 + a, body_start + 1 + b)
                    if clause:
                        pending.append((key, fact(start + left, clause), "create_clause", None))
                left, tail = source_clause(raw, close + 1, len(statement))
                if tail:
                    unresolved(key, start + left, tail)
                continue
            for pattern in OTHER_TARGETS:
                if (match := pattern.match(statement)) and (key := table_key(match["table"], tables)):
                    unresolved(key, start, raw, table_ddl_reason(statement))
                    break
            if re.match(r'DO\b', statement, re.I):
                for key, offset, excerpt in procedural_ddl(raw, tables):
                    unresolved(key, start + offset, excerpt, PROCEDURAL)

    for order, (key, location, kind, info) in enumerate(pending):
        table = tables[key]
        if kind in {"add_column", "create_clause"}:
            entries = reflect_definition(table, tables, location, order, column_changes[key],
                                         constraint_changes[key], kind == "add_column")
        elif kind == "alter":
            clean = _mask_sql(location["raw"], preserve_strings=True)[0].strip()
            if info and column_changes[key][info[:2]] > order:
                entries = [migration_entry(location, "historical", HISTORICAL)]
            elif reflected_alter(clean, table, info):
                entries = []
            else:
                entries = [migration_entry(location, "active", ACTIVE)]
        else:
            entries = [migration_entry(location, "active", info)]
        table["unparsed"].extend(entries)
