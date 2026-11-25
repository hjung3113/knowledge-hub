"""Render the two database reference pages from the catalog and reviewed prose."""

from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
import re

from scripts.source_refs import git_fields

DOC_DIR = Path("apps/docs/content/docs/server-data/database")
CATALOG_DIR = Path("atlas/db")
PROSE_PATH = Path(__file__).with_name("db_schema_prose.json")
HUB = "/docs/server-data/database/"
FINDING = HUB + "finding/"
FINDING_FEATURE = "/docs/features/finding/"
KINDS = {
    "primary_key": "기본 키", "foreign_key": "외래 키", "unique": "고유 제약",
    "unique_index": "고유 인덱스", "index": "인덱스", "check": "체크 제약",
}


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


def frontmatter(title, description, catalog, status, date):
    return "\n".join([
        "---", f"title: {title}", f"description: {description}", "full: true",
        f"status: {status}", "feature_bundle: database",
        f"source_repository: {catalog['repository']}", f"source_revision: {catalog['revision']}",
        *([f"verified_at: {date}"] if status == "verified" else []), "---",
    ])


def diagram(kind, title, lines):
    return "\n".join([f"```mermaid", kind, "    %% atlas: db-reference", f"    accTitle: {title}",
                      *(f"    {line}" for line in lines), "```"])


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


def slug_link(table, catalog):
    schema, name = table.split(".")
    if schema == "finding" and table in catalog["tables"]:
        return f"[{code(table)}](#{name})"
    return code(table)


def source_link(label, row, catalog):
    path = row["path"]
    lines = f"#L{row['line']}-L{row['end_line']}" if "line" in row else ""
    return f"[{label}](https://github.com/{catalog['repository']}/blob/{catalog['revision']}/{path}{lines})"


def snippet(raw, language="ts"):
    if "\n" in raw or "``" in raw:
        return f"\n\n```{language}\n" + raw + "\n```\n"
    return " " + code(raw)


def fk_text(fk, reverse, catalog):
    source = fk["source_table"] if reverse else fk["target_table"]
    label = "마이그레이션" if fk["path"].endswith(".sql") else "선언"
    columns = fk["columns"]
    target = fk["target_columns"]
    from_cols, to_cols = (columns, target) if reverse else (target, columns)
    action = f" · 삭제 동작 {code(fk['on_delete'])}" if fk["on_delete"] else ""
    return (f"- {slug_link(source, catalog)} ({', '.join(map(code, from_cols))}) "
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


def table_section(table, role, catalog, sources):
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
        blocks.extend([f"### {label}", "\n".join(fk_text(fk, reverse, catalog) for fk in table[field]) or "추출된 외래 키 없음"])
    unresolved = [row for row in table["unparsed"] if row.get("status", "active") == "active"]
    if unresolved:
        blocks.append(f"### 추출 못 함 [#{name}-unresolved]")
        for row in unresolved:
            reason = row.get("reason", "테이블 선언에서 이 항목을 해석할 수 없습니다.")
            language = "sql" if row["path"].endswith(".sql") else "ts"
            blocks.append(f"- {reason} {source_link('근거', row, catalog)}{snippet(row['raw'], language)}")
    blocks.append(f"### 사용처 [#{name}-api]")
    blocks.append(f"[Finding 기능 ERD]({FINDING_FEATURE}erd/)")
    routes = defaultdict(list)
    for row in table["apis"]:
        routes[row["method"], row["route"]].append(row)
    if routes:
        rows = []
        chains = []
        for (method, route), matches in sorted(routes.items()):
            route_name = code(f"{method} {route}")
            handler = source_link("라우트", matches[0]["handler"], catalog)
            rows.append(f"- {route_name} · {handler}")
            chains.append(f"- {route_name}")
            for match in matches:
                chain = [source_link(f"호출 {index}", location, catalog)
                         for index, location in enumerate(match["chain"], 1)]
                chain.append(source_link("테이블 쿼리", match["operation"], catalog))
                chains.append("  - " + " → ".join(chain))
        blocks.extend(["\n".join(rows),
                       "<details>\n<summary>테이블 쿼리까지의 호출 경로</summary>\n\n"
                       + "\n".join(chains) + "\n\n</details>"])
    blocks.append(f"### 관련 마이그레이션 [#{name}-migrations]")
    blocks.append("\n".join(f"- {source_link(code(Path(path).name), {'path': path}, catalog)}"
                            for path in table["migrations"]) or "이 테이블 이름을 명시한 SQL 파일 없음")
    return "\n\n".join(blocks)


def render(catalog, bundle, *, status="verified", verified_at=None):
    prose = json.loads(PROSE_PATH.read_text(encoding="utf-8"))
    if bundle["revision"] != catalog["revision"] or bundle["repository"] != catalog["repository"]:
        raise ValueError("Database bundle revision/repository disagrees with the catalog")
    sources = {row["ref"]: row for row in bundle["sources"] if row["kind"] == "git"}
    date = verified_at or bundle["collected_at"].split("T")[0]
    tables = catalog["tables"]
    counts = Counter(row["schema"] for row in tables.values())
    summary = prose["database"]
    relations = cross_schema_counts(catalog)
    role_basis = f"역할 설명은 고정 커밋 {code(catalog['revision'][:7])}의 구현을 기준으로 합니다."
    rows = []
    for schema in catalog["schemas"]:
        role, owner, refs = prose["schemas"].get(schema, ("", "—", ()))
        name = f"[{code(schema)}]({FINDING})" if schema == "finding" else code(schema)
        rows.append((name, cited(role, refs, sources, compact=True) if role else "—",
                     owner.replace(" ", "\u00a0"), str(counts[schema]),
                     "—" if schema == "core" else str(relations[schema, "core"])))
    overview = [
        frontmatter("데이터베이스", "플랫폼 데이터베이스의 스키마와 테이블 관계", catalog, status, date),
        cited(summary["text"], summary["sources"], sources),
        "## 스키마 목록",
        f"스키마 {len(catalog['schemas'])}개 · 테이블 {len(tables)}개 · SQL 마이그레이션 {len(catalog['migrations'])}개",
        role_basis,
        grid(["스키마", "역할", "담당 기능·메뉴", "테이블\u00a0수", "core 참조 외래\u00a0키"], rows),
        "## 스키마 사이의 연결",
        "화살표는 참조하는 스키마에서 참조를 받는 스키마로 향합니다. 표와 도식의 숫자는 테이블 선언과 수집기가 해석한 SQL 마이그레이션을 반영한 스키마 간 외래 키 수이며, 복합 키는 한 건으로 세고 해석하지 못한 DDL은 집계에서 제외합니다.",
        *cross_schema_diagram(relations, catalog["schemas"]),
    ]

    pilot = [table for table in tables.values() if table["schema"] == "finding"]
    roles = {table["name"]: prose["finding_tables"].get(table["name"], {"label": table["name"], "text": ""})
             for table in pilot}
    relation_lines = ["direction LR", *(f'{name}["{role["label"]}"]' for name, role in roles.items())]
    for table in pilot:
        unique_keys = [set(row["columns"]) for row in table["constraints"]
                       if row["kind"] in {"primary_key", "unique", "unique_index"} and row.get("columns") and not row.get("predicate")]
        required = {c["name"] for c in table["columns"] if c["not_null"]}
        for fk in table["foreign_keys"]:
            if fk["target_table"].startswith("finding."):
                parent = "||" if set(fk["columns"]) <= required else "|o"
                children = "o|" if any(key <= set(fk["columns"]) for key in unique_keys) else "o{"
                relation_lines.append(f'{fk["target_table"].split(".")[1]} {parent}..{children} {table["name"]} : "{", ".join(fk["columns"])}"')

    finding = [
        frontmatter("Finding 스키마", "문제 기록과 댓글, 근거 하이라이트를 저장하는 테이블", catalog, status, date),
        role_basis,
        cited(prose["schemas"]["finding"][0], prose["schemas"]["finding"][2], sources),
        "## 테이블 관계",
        diagram("erDiagram", "Finding 스키마 내부의 테이블 관계", relation_lines),
        "같은 스키마 안의 외래 키를 표시합니다. 다른 스키마와의 연결은 각 테이블의 ‘참조하는 테이블’과 ‘참조하는 쪽 테이블’에서 볼 수 있습니다.",
        "\n".join(f"- [{roles[table['name']]['label']}](#{table['name']})" for table in pilot),
        "사용처에는 Finding, VOC, 설문, VOC 클러스터, 작업 요청의 등록된 API 중에서 테이블 쿼리까지 호출 경로를 코드로 따라갈 수 있는 경우를 표시합니다.",
        *(table_section(table, roles[table["name"]], catalog, sources) for table in pilot),
        "## 확인 필요",
        *(cited(q["text"], q["sources"], sources) for q in prose["questions"]),
    ]
    return {"index.mdx": "\n\n".join(overview) + "\n", "finding.mdx": "\n\n".join(finding) + "\n",
            "meta.json": '{\n  "title": "데이터베이스",\n  "pages": ["finding"]\n}\n'}


def page_verification(root):
    """Preserve the sync workflow's review status in later regenerations."""
    overview = root / DOC_DIR / "index.mdx"
    if not overview.is_file():
        return "verified", None
    text = overview.read_text(encoding="utf-8")
    matter = text.split("---", 2)[1]
    revision = re.search(r"(?m)^source_revision: [a-f0-9]{40}$", matter)
    if revision:
        status = re.search(r"(?m)^status: (draft|verified)$", matter)
        verified_at = re.search(r"(?m)^verified_at: (\d{4}-\d{2}-\d{2})$", matter)
        if status:
            return status[1], verified_at[1] if verified_at else None
    return "verified", None
