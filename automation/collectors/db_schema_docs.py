"""Render the database reference pages from the catalog and reviewed prose."""

from collections import Counter, defaultdict
from html import escape, unescape
import json
from pathlib import Path
import re

from scripts.source_refs import git_fields
from automation.verification import excerpt_hash, reviewed_status

DOC_DIR = Path("apps/docs/content/docs/server-data/database")
CATALOG_DIR = Path("atlas/db")
PROSE_PATH = Path(__file__).with_name("db_schema_prose.json")
HUB = "/docs/server-data/database/"
FINDING_FEATURE = "/docs/features/finding/erd/"
# Schemas with their own page, in navigation order.
PAGES = (
    "core", "dashboard", "eqv", "finding", "improvement", "knowledge", "log_datasets", "log_explorer",
    "log_lifecycle", "log_rules", "permission", "platform", "survey", "task", "task_request", "voc", "voc_cluster",
)
ERD_TABLE_LIMIT = 7
# Mermaid wraps an ER edge label near 200 px and breaks a longer word anywhere.
EDGE_COLUMN_CHARS = 20
KINDS = {
    "primary_key": "기본 키", "foreign_key": "외래 키", "unique": "고유 제약",
    "unique_index": "고유 인덱스", "index": "인덱스", "check": "체크 제약",
}
SOURCE_LINK = re.compile(
    r'https://github\.com/([^/]+/[^/]+)/blob/([a-f0-9]{40})/([^\s)#]+)(?:#L(\d+)(?:-L(\d+))?)?'
    r'|<SourceRef kind="git" repo="([^"]+)" rev="([a-f0-9]{40})" path="([^"]+)"'
    r'(?: lines="L(\d+)(?:-L(\d+))?")? />'
)
PAGE = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.S)
STATUS_FIELDS = re.compile(r"(?m)^(status|verified_at|feature_bundle|source_repository|source_revision): (.*)$")
CARRY_METADATA = re.compile(r"(?m)^(?:status|verified_at|source_revision): .*\n?")



def code(text):
    # GFM processes table pipes before its inline-code parser.
    fence = "``" if "`" in text else "`"
    return f"{fence} {text.replace('|', chr(92) + '|')} {fence}"


def grid(headers, rows):
    def row(parts):
        return "| " + " | ".join(parts) + " |"
    return "\n".join([row(headers), row(["---"] * len(headers)), *(row(parts) for parts in rows)])


def evidence(ref, sources):
    if ref not in sources:
        raise ValueError(f"Missing database prose evidence in the bundle: {ref}")
    attrs = git_fields(sources[ref])
    return "<SourceRef " + " ".join(f'{key}="{escape(value, quote=True)}"' for key, value in attrs.items()) + " />"


def cited(text, refs, sources, *, compact=False):
    links = " ".join(evidence(ref, sources) for ref in dict.fromkeys(refs))
    if compact:
        links = f"<details><summary>근거</summary>{links}</details>"
    return text + " " + links


def frontmatter(title, description, catalog):
    return "\n".join([
        "---", f"title: {title}", f"description: {description}", "full: true",
        "status: draft", "feature_bundle: database",
        f"source_repository: {catalog['repository']}", f"source_revision: {catalog['revision']}",
        "---",
    ])


def diagram(kind, title, lines, *markers):
    return "\n".join([f"```mermaid", kind, "    %% atlas: db-reference", *(f"    %% atlas: {marker}" for marker in markers),
                      f"    accTitle: {title}", *(f"    {line}" for line in lines), "```"])


def cross_schema_counts(catalog):
    return Counter(
        (table["schema"], fk["target_table"].split(".")[0])
        for table in catalog["tables"].values() for fk in table["foreign_keys"]
        if table["schema"] != fk["target_table"].split(".")[0]
    )


def cross_schema_diagram(counts, schemas):
    edges = []
    connected = set()
    for (source, target), count in sorted(counts.items()):
        if "core" in (source, target):
            continue
        connected.update((source, target))
        edges.append(f'{source}["{source}"] -->|{count}| {target}["{target}"]')
    if edges:
        yield diagram("flowchart TB", "공통 스키마 외의 연결", edges)
    isolated = [code(schema) for schema in schemas if schema != "core" and schema not in connected]
    if isolated:
        yield ", ".join(isolated) + " 스키마는 이 도식에 표시할 공통 스키마 외의 연결이 없습니다."


def page_path(schema):
    return HUB + schema + "/"


def pages_of(catalog):
    """Page schemas in navigation order, limited to the schemas the catalog holds."""
    return [schema for schema in PAGES if schema in catalog["schemas"]]


def slug_link(table, catalog, schema):
    """Link a table to its section: a page anchor on the same page, the schema page otherwise."""
    target_schema, name = table.split(".")
    if target_schema in pages_of(catalog) and table in catalog["tables"]:
        anchor = "" if target_schema == schema else page_path(target_schema)
        return f"[{code(table)}]({anchor}#{name})"
    return code(table)


def source_link(label, row, catalog):
    path = row["path"]
    lines = f"#L{row['line']}-L{row['end_line']}" if "end_line" in row else (
        f"#L{row['line']}" if "line" in row else "")
    return f"[{label}](https://github.com/{catalog['repository']}/blob/{catalog['revision']}/{path}{lines})"


def snippet(raw, language="ts"):
    if "\n" in raw or "``" in raw:
        return f"\n\n```{language}\n" + raw + "\n```\n"
    return " " + code(raw)


def fk_text(fk, reverse, catalog, schema):
    source = fk["source_table"] if reverse else fk["target_table"]
    label = "마이그레이션" if fk["path"].endswith(".sql") else "선언"
    columns = fk["columns"]
    target = fk["target_columns"]
    from_cols, to_cols = (columns, target) if reverse else (target, columns)
    action = f" · 삭제 동작 {code(fk['on_delete'])}" if fk["on_delete"] else ""
    return (f"- {slug_link(source, catalog, schema)} ({', '.join(map(code, from_cols))}) "
            f"{'→' if reverse else '←'} {', '.join(map(code, to_cols))}{action} "
            f"{source_link(label, fk, catalog)}")


DEFAULT_LABELS = {"defaultRandom()": "자동으로 ID 생성", "defaultNow()": "현재 시각"}


def default_text(default):
    if not default:
        return "—"
    raw = default["raw"]
    if default["kind"] == "builder":
        spelling = re.sub(r"\s+", "", raw).removeprefix(".")
        if label := DEFAULT_LABELS.get(spelling):
            return f"{label} ({code(spelling)})"
    return "아래 선언 참조" if "\n" in raw else code(raw)


def table_section(table, role, catalog, sources, schema):
    name = table["name"]
    rows = [
        (code(c["name"]), code(c["type"] or c["type_declaration"]),
         "불가" if c["not_null"] else "가능" if c["not_null"] is False else "추출 못 함",
         default_text(c["default"]))
        for c in table["columns"]
    ]
    blocks = [
        f"## {role['label']} [#{name}]",
        f"{code(name)} · {source_link('테이블 선언', table, catalog)}",
        cited(role["text"], role["sources"], sources) if role["text"] else "",
        "### 열",
        grid(["SQL 열", "타입", "빈 값", "기본값"], rows),
    ]
    for column in table["columns"]:
        if column["default"] and "\n" in column["default"]["raw"]:
            blocks.append(f"- {code(column['name'])} 기본값{snippet(column['default']['raw'])}")
    blocks.append("### 제약과 인덱스")
    for row in table["constraints"]:
        label = code(row["name"]) if row.get("name") else ""
        columns = " · " + ", ".join(map(code, row["columns"])) if row.get("columns") else ""
        language = "sql" if row["path"].endswith(".sql") else "ts"
        source_label = "마이그레이션" if language == "sql" else "선언"
        blocks.append(f"- {KINDS[row['kind']]} {label}{columns} {source_link(source_label, row, catalog)}{snippet(row['raw'], language)}")
    for label, field, reverse in [("참조하는 테이블", "foreign_keys", False), ("참조하는 쪽 테이블", "referenced_by", True)]:
        blocks.extend([f"### {label}", "\n".join(fk_text(fk, reverse, catalog, schema) for fk in table[field]) or "추출된 외래 키 없음"])
    unresolved = [row for row in table["unparsed"] if row.get("status", "active") == "active"]
    if unresolved:
        blocks.append(f"### 추출 못 함 [#{name}-unresolved]")
        for row in unresolved:
            reason = row.get("reason", "테이블 선언에서 이 항목을 해석할 수 없습니다.")
            language = "sql" if row["path"].endswith(".sql") else "ts"
            blocks.append(f"- {reason} {source_link('근거', row, catalog)}{snippet(row['raw'], language)}")
    blocks.append(f"### 사용처 [#{name}-api]")
    if schema == "finding":
        blocks.append(f"[Finding 기능 ERD]({FINDING_FEATURE})")
    routes = route_usage(table, catalog)
    if routes:
        blocks.extend(["\n".join(f"- {label} · {handler}" for label, handler, _ in routes.values()),
                       "<details>\n<summary>테이블 쿼리까지의 호출 경로</summary>\n\n"
                       + "\n".join(f"- {label}\n" + "\n".join(chains)
                                   for label, _, chains in routes.values()) + "\n\n</details>"])
    else:
        blocks.append("등록된 API 중에서 호출 경로를 따라간 사용처 없음")
    blocks.append(f"### 관련 마이그레이션 [#{name}-migrations]")
    blocks.append("\n".join(f"- {source_link(code(Path(path).name), {'path': path}, catalog)}"
                            for path in table["migrations"]) or "이 테이블 이름을 명시한 SQL 파일 없음")
    return "\n\n".join(blocks)


def route_usage(table, catalog):
    routes = defaultdict(list)
    for row in table["apis"]:
        routes[row["method"], row["route"]].append(row)
    rendered = {}
    for (method, route), matches in sorted(routes.items()):
        chains = []
        for match in matches:
            chain = [source_link(f"호출 {index}", location, catalog)
                     for index, location in enumerate(match["chain"], 1)]
            chain.append(source_link("테이블 쿼리", match["operation"], catalog))
            chains.append("  - " + " → ".join(chain))
        route_name = f"{method} {route}"
        rendered[route_name] = code(route_name), source_link("라우트", matches[0]["handler"], catalog), chains
    return rendered


def erd_groups(schema, tables):
    """Pack hub chunks, preferring shared tables before filling space with independent groups."""
    children = defaultdict(list)
    for table in tables:
        for target in dict.fromkeys(fk["target_table"] for fk in table["foreign_keys"]):
            target_schema, hub = target.split(".")
            if target_schema == schema:
                children[hub].append(table["name"])

    groups = []
    linked = set()
    for hub, sources in sorted(children.items()):
        referring = [name for name in sources if name != hub]
        linked.update([hub, *referring])
        chunk_size = ERD_TABLE_LIMIT - 1
        for offset in range(0, len(referring) or 1, chunk_size):
            chunk = referring[offset:offset + chunk_size]
            # The hub is displayed in every chunk, but only the first owns its self-FKs.
            owners = [hub, *chunk] if offset == 0 and hub in sources else chunk
            groups.append(({hub, *chunk}, [(hub, owners)]))

    while True:
        best = None
        best_score = (0, 0)
        for index, (names, _) in enumerate(groups):
            for other_index in range(index + 1, len(groups)):
                other_names, _ = groups[other_index]
                combined = names | other_names
                if len(combined) <= ERD_TABLE_LIMIT:
                    score = (len(names & other_names), len(combined))
                    if score > best_score:
                        best = (index, other_index, combined)
                        best_score = score
        if best is None:
            break
        index, other_index, names = best
        _, chunks = groups.pop(other_index)
        groups[index] = (names, groups[index][1] + chunks)

    loose = [table["name"] for table in tables if table["name"] not in linked]
    return groups, loose


def edge_label(columns):
    """Break long ER labels between columns or at an underscore."""
    if len(", ".join(columns)) <= EDGE_COLUMN_CHARS:
        return ", ".join(columns)
    lines = []
    for column in columns:
        parts = []
        while len(column) > EDGE_COLUMN_CHARS:
            cut = column.rfind("_", 0, EDGE_COLUMN_CHARS) + 1
            if not cut:
                break
            parts.append(column[:cut])
            column = column[cut:]
        lines.append("<br>".join([*parts, column]))
    return ",<br>".join(lines)


def erd_lines(schema, names, members, roles, chunks):
    """Render the FKs owned by the chunks, including parallel edges."""
    lines = ["direction LR", *(f'{name}["{roles[name]["label"]}"]' for name in sorted(names))]
    for hub, owners in chunks:
        for name in owners:
            table = members[name]
            unique_keys = [set(row["columns"]) for row in table["constraints"]
                           if row["kind"] in {"primary_key", "unique", "unique_index"} and row.get("columns") and not row.get("predicate")]
            required = {c["name"] for c in table["columns"] if c["not_null"]}
            for fk in table["foreign_keys"]:
                if fk["target_table"] == f"{schema}.{hub}":
                    left = "||" if set(fk["columns"]) <= required else "|o"
                    right = "o|" if any(key <= set(fk["columns"]) for key in unique_keys) else "o{"
                    lines.append(f'{hub} {left}..{right} {name} : "{edge_label(fk["columns"])}"')
    return lines


def erd_sections(schema, tables, roles, groups):
    """Yield a heading and diagram for each packed group."""
    members = {table["name"]: table for table in tables}
    hub_counts = Counter(hub for _, chunks in groups for hub, _ in chunks)
    for names, chunks in groups:
        lines = erd_lines(schema, names, members, roles, chunks)
        markers = ("er-self-reference",) if any(hub in owners for hub, owners in chunks) else ()
        subjects = []
        for hub, owners in sorted(chunks):
            label = roles[hub]["label"]
            if hub_counts[hub] > 1:
                first, *rest = (name for name in owners if name != hub)
                suffix = " 등" if rest else ""
                label += f" ({roles[first]['label']}{suffix})"
            subjects.append(label)
        subject = " · ".join(subjects)
        yield (f"### {subject} 관련 외래 키",
               diagram("erDiagram", f"{schema} 스키마 내부의 테이블 관계 · {subject}",
                       lines, *markers))


def view_notes(catalog, schema):
    """Say which view reads count as uses of a table of this schema, linking the view definition."""
    for view, definition in catalog.get("views", {}).items():
        if definition["table"].split(".")[0] == schema:
            yield (f"{code(view)} 뷰를 읽거나 쓰는 쿼리는 {code(definition['table'])} 테이블의 사용으로 표시합니다. "
                   f"{source_link('뷰 선언', definition, catalog)}")


def route_coverage(catalog):
    trace = catalog.get("route_trace", {"total": 0, "traced": 0, "skipped": {}, "partial": {}})
    skipped_kinds = {
        "menu_dispatch": "메뉴 포트",
        "outside_modules": "수집 범위 밖 등록",
        "unresolved_registration": "핸들러 등록 미해결",
        "unresolved_call_or_branch": "호출·분기 미해결",
        "analysis_budget": "분석 한도",
        "no_table_operation": "확인된 테이블 연산 없음",
    }
    partial_kinds = {
        "analysis_budget": "분석 한도",
        "dynamic_loop": "동적 반복",
        "exception_handler": "예외 처리 분기",
        "recursive_call": "재귀 호출",
        "unresolved_branch": "분기 미해결",
        "unresolved_call": "호출 미해결",
        "unsupported_effect": "할당·부수 효과 미해결",
        "unsupported_statement": "지원 밖 구문",
    }
    skipped = ", ".join(f"{skipped_kinds[kind]} {count}개" for kind, count in sorted(trace["skipped"].items()))
    partial = ", ".join(f"{partial_kinds[kind]} {count}개" for kind, count in sorted(trace["partial"].items()))
    return (
        f"전체 API {trace['total']}개 중 {trace['traced']}개에서 테이블 연산을 확인했고 "
        f"{trace['total'] - trace['traced']}개는 사용처에서 생략했습니다"
        f"{f'({skipped})' if skipped else ''}. "
        + (f"연산을 확인한 API에서도 일부 경로는 생략했습니다(중복 집계: {partial}). " if partial else "")
        + "이 수치는 전체 API 카탈로그 기준입니다."
    )


def schema_page(schema, catalog, sources, prose):
    tables = [table for table in catalog["tables"].values() if table["schema"] == schema]
    roles = {table["name"]: prose.get(f"{schema}_tables", {}).get(table["name"], {"label": table["name"], "text": ""})
             for table in tables}
    role = prose["schemas"].get(schema, ("", "—", ()))[0]
    questions = prose.get("questions" if schema == "finding" else f"{schema}_questions", [])
    groups, loose = erd_groups(schema, tables)
    sections = list(erd_sections(schema, tables, roles, groups))
    grouped = len(sections) > 1
    relations = [
        "## 테이블 관계",
        *(part for heading, chart in sections for part in (heading, chart) if part),
    ]
    cross_links = "다른 스키마와의 연결은 각 테이블의 ‘참조하는 테이블’과 ‘참조하는 쪽 테이블’에서 볼 수 있습니다."
    if not sections:
        relations.append(f"이 스키마의 테이블 사이에는 외래 키가 없습니다. {cross_links}")
    elif grouped:
        relations.append(f"외래 키를 여러 도식으로 나누어 표시합니다. 테이블은 여러 도식에 나타날 수 있습니다. {cross_links}")
    else:
        relations.append(f"같은 스키마 안의 외래 키를 표시합니다. {cross_links}")
    if loose and sections:
        names = ", ".join(f"{roles[name]['label']}({code(name)})" for name in loose)
        relations.append(f"이 스키마 안에서 외래 키로 연결되지 않는 테이블은 {names}입니다.")
    usage = [
        "사용처에는 등록 경로가 확인된 Fastify 핸들러에서 직접 호출, "
        "서비스·팩터리 메서드 호출, 등록의 메서드·경로로 고른 콜백 호출, "
        "트랜잭션·고정 배열에서 실행되는 콜백을 따라 확인한 Drizzle 연산과 실행 SQL을 표시합니다. "
        "대기·반환·명시적으로 실행된 쿼리만 집계합니다. "
        f"메뉴 포트({code('POST /api/v1/menu-query')}, {code('POST /api/v1/menu-action')})는 추적 범위에서 제외합니다. "
        + route_coverage(catalog),
        *view_notes(catalog, schema),
    ]
    return "\n\n".join([
        frontmatter(f"{schema} 스키마", prose["page_descriptions"][schema], catalog),
        "역할 설명은 고정 커밋 " + code(catalog['revision'][:7]) + "의 구현을 기준으로 합니다.",
        *([cited(role, prose["schemas"][schema][2], sources)] if role else []),
        "[테이블 목록으로 이동](#table-index)",
        "## 테이블 목록 [#table-index]",
        "\n".join(f"- [{roles[table['name']]['label']}](#{table['name']})" for table in tables),
        *relations,
        *usage,
        *(table_section(table, roles[table["name"]], catalog, sources, schema) for table in tables),
        *(["## 확인 필요", *(cited(q["text"], q["sources"], sources) for q in questions)] if questions else []),
    ]) + "\n"


def render(catalog, bundle):
    prose = json.loads(PROSE_PATH.read_text(encoding="utf-8"))
    if bundle["revision"] != catalog["revision"] or bundle["repository"] != catalog["repository"]:
        raise ValueError("Database bundle revision/repository disagrees with the catalog")
    sources = {row["ref"]: row for row in bundle["sources"] if row["kind"] == "git"}
    tables = catalog["tables"]
    counts = Counter(row["schema"] for row in tables.values())
    summary = prose["database"]
    totals = f"스키마 {len(catalog['schemas'])}개 · 테이블 {len(tables)}개 · SQL 마이그레이션 {len(catalog['migrations'])}개"
    if inventory_sources := summary.get("inventory_sources"):
        totals = cited(totals, inventory_sources, sources)
    relations = cross_schema_counts(catalog)
    pages = pages_of(catalog)
    role_basis = f"역할 설명은 고정 커밋 {code(catalog['revision'][:7])}의 구현을 기준으로 합니다."
    rows = []
    for schema in catalog["schemas"]:
        role, owner, refs = prose["schemas"].get(schema, ("", "—", ()))
        name = f"[{code(schema)}]({page_path(schema)})" if schema in pages else code(schema)
        rows.append((name, cited(role, refs, sources, compact=True) if role else "—",
                     owner.replace(" ", "\u00a0"), str(counts[schema]),
                     "—" if schema == "core" else str(relations[schema, "core"])))
    overview = [
        frontmatter("데이터베이스", "플랫폼 데이터베이스의 스키마와 테이블 관계", catalog),
        cited(summary["text"], summary["sources"], sources),
        "## 스키마 목록",
        totals,
        role_basis,
        grid(["스키마", "역할", "담당 기능·메뉴", "테이블\u00a0수", "core 참조 외래\u00a0키"], rows),
        "## 스키마 사이의 연결",
        "화살표는 참조하는 스키마에서 참조를 받는 스키마로 향합니다. 표와 도식의 숫자는 테이블 선언과 수집기가 해석한 SQL 마이그레이션을 반영한 스키마 간 외래 키 수이며, 복합 키는 한 건으로 세고 해석하지 못한 DDL은 집계에서 제외합니다.",
        *cross_schema_diagram(relations, catalog["schemas"]),
    ]
    return {
        "index.mdx": "\n\n".join(overview) + "\n",
        **{f"{schema}.mdx": schema_page(schema, catalog, sources, prose) for schema in pages},
        "meta.json": "{\n  \"title\": \"데이터베이스\",\n  \"pages\": " + json.dumps(pages) + "\n}\n",
    }


def mark_verified(content, verified_at):
    matter, body = PAGE.fullmatch(content).groups()
    matter = matter.replace("\nstatus: draft\n", "\nstatus: verified\n", 1)
    return f"---\n{matter}\nverified_at: {verified_at}\n---\n{body}"


def verified_date(content, bundle):
    """Read an explicit reviewed status from a page at the prior bundle pin."""
    page = PAGE.fullmatch(content)
    if not page:
        return None
    fields = STATUS_FIELDS.findall(page[1])
    metadata = dict(fields)
    if len(metadata) != len(fields) or metadata.get("status") != "verified":
        return None
    status = reviewed_status(metadata, bundle, "database")
    return status[1] if status else None


def normalize_evidence(text, catalog, read_blob, *, citations=None):
    """Replace locators at this pin with citation hashes so true moves compare equal."""
    revision = catalog["revision"]

    def cite(match):
        url_repo, url_rev, url_path, url_first, url_last, repo, rev, path, first, last = match.groups()
        if (url_repo or repo, url_rev or rev) != (catalog["repository"], revision):
            return match[0]
        path = url_path or unescape(path)
        first, last = url_first or first, url_last or last
        try:
            digest = excerpt_hash(read_blob(revision, path), int(first) if first else None,
                                  int(last) if last else None)
        except (OSError, ValueError, RuntimeError, KeyError):
            if citations is None:
                raise
            digest = None
        if citations is not None:
            locator = path + (f"#L{first}" if first else "") + (f"-L{last}" if last else "")
            citations.append((locator, digest))
            return "[git evidence]"
        return f"[git evidence: {digest}]"

    return SOURCE_LINK.sub(cite, text)


def page_claim(content, catalog, read_blob, *, citations=None):
    """Compare published prose and evidence, including the title and description."""
    matter, body = PAGE.fullmatch(content).groups()
    revision = catalog["revision"][:7]
    basis = "역할 설명은 고정 커밋 {}의 구현을 기준으로 합니다."
    body = body.replace(basis.format(code(revision)), basis.format(code("revision")), 1)
    # This exact generated rollup describes the whole API, independent of this page's route rows.
    body = body.replace(route_coverage(catalog), "[API coverage totals]", 1)
    return CARRY_METADATA.sub("", matter), normalize_evidence(body, catalog, read_blob, citations=citations)


def route_evidence(catalog, read_blob):
    return {
        (table, route): normalize_evidence("\n".join([handler, *chains]), catalog, read_blob)
        for table, row in catalog["tables"].items() if row["schema"] in pages_of(catalog)
        for route, (_, handler, chains) in route_usage(row, catalog).items()
    }
