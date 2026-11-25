"""Render the two database reference pages from the catalog and reviewed prose."""

from collections import Counter, defaultdict
from itertools import batched
import json
from pathlib import Path
import re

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


def evidence(path, catalog, sources):
    if path not in sources:
        raise ValueError(f"Missing database prose evidence in the bundle: {path}")
    return (f'<SourceRef kind="git" repo="{catalog["repository"]}" rev="{catalog["revision"]}" '
            f'path="{path}" />')


def cited(text, paths, catalog, sources):
    return text + " " + " ".join(evidence(path, catalog, sources) for path in sorted(set(paths)))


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


def cross_schema_diagrams(catalog):
    counts = Counter(
        (table["schema"], fk["target_table"].split(".")[0])
        for table in catalog["tables"].values() for fk in table["foreign_keys"]
        if table["schema"] != fk["target_table"].split(".")[0]
    )
    groups = defaultdict(list)
    for (source, target), count in sorted(counts.items()):
        groups[target].append(f'{source}["{source}"] -->|{count}| {target}["{target}"]')

    # Keep the busiest schema's incoming edges on narrow panels to preserve labels.
    for idx, edges in enumerate(batched(groups.pop("core", ()), 5), 1):
        yield diagram("flowchart TB", f"공통 스키마 참조 {idx}", edges)
    other_edges = [edge for target in sorted(groups) for edge in groups[target]]
    connected = {node for pair in counts for node in pair}
    isolated = [f'{name}["{name}"]' for name in catalog["schemas"] if name not in connected]
    for idx, edges in enumerate(batched(other_edges + isolated, 3), 1):
        yield diagram("flowchart LR", f"다른 스키마 참조 {idx}", edges)


def slug_link(table, catalog):
    schema, name = table.split(".")
    if schema == "finding" and table in catalog["tables"]:
        return f"[{code(table)}](#{name})"
    return code(table)


def source_link(label, row, catalog):
    path = row["path"]
    lines = f"#L{row['line']}-L{row['end_line']}" if "line" in row else ""
    return f"[{label}](https://github.com/{catalog['repository']}/blob/{catalog['revision']}/{path}{lines})"


def snippet(raw):
    if "\n" in raw or "``" in raw:
        return "\n\n```ts\n" + raw + "\n```\n"
    return " " + code(raw)


def fk_text(fk, reverse, catalog):
    source = fk["source_table"] if reverse else fk["target_table"]
    columns = fk["columns"]
    target = fk["target_columns"]
    from_cols, to_cols = (columns, target) if reverse else (target, columns)
    action = f" · 삭제 동작 {code(fk['on_delete'])}" if fk["on_delete"] else ""
    return (f"- {slug_link(source, catalog)} ({', '.join(map(code, from_cols))}) "
            f"{'→' if reverse else '←'} {', '.join(map(code, to_cols))}{action} "
            f"{source_link('선언', fk, catalog)}")


def table_section(table, role, catalog, sources):
    name = table["name"]
    rows = [
        (code(c["name"]), code(c["type"] or c["type_declaration"]),
         "필수" if c["not_null"] else "허용" if c["not_null"] is False else "추출 못 함",
         code(c["default"]["raw"]) if c["default"] and "\n" not in c["default"]["raw"] else
         "아래 선언 참조" if c["default"] else "—")
        for c in table["columns"]
    ]
    blocks = [
        f"## {name}",
        (cited(role, ["apps/platform-api/src/db/schema/finding.ts"], catalog, sources) + " " if role else "") +
        source_link("테이블 선언", table, catalog),
        "### 열",
        grid(["SQL 열", "타입", "NULL 제약", "기본값"], rows),
    ]
    for column in table["columns"]:
        if column["default"] and "\n" in column["default"]["raw"]:
            blocks.append(f"- {code(column['name'])} 기본값{snippet(column['default']['raw'])}")
    blocks.append("### 제약과 인덱스")
    for row in table["constraints"]:
        label = code(row["name"]) if row.get("name") else ""
        columns = " · " + ", ".join(map(code, row["columns"])) if row.get("columns") else ""
        blocks.append(f"- {KINDS[row['kind']]} {label}{columns} {source_link('선언', row, catalog)}{snippet(row['raw'])}")
    for label, field, reverse in [("참조하는 테이블", "foreign_keys", False), ("참조하는 쪽 테이블", "referenced_by", True)]:
        blocks.extend([f"### {label}", "\n".join(fk_text(fk, reverse, catalog) for fk in table[field]) or "추출된 외래 키 없음"])
    if table["unparsed"]:
        blocks.append("### 추출 못 함")
        for row in table["unparsed"]:
            blocks.append(f"- {code(row['kind'])} {source_link('선언', row, catalog)}{snippet(row['raw'])}")
    blocks.append("### 사용처")
    blocks.append(f"[Finding 기능 ERD]({FINDING_FEATURE}erd/)")
    routes = defaultdict(list)
    for row in table["apis"]:
        routes[row["method"], row["route"]].append(row)
    if routes:
        rows = []
        for (method, route), matches in sorted(routes.items()):
            evidence_links = [source_link("라우트", matches[0]["handler"], catalog),
                              source_link("서비스", matches[0]["service"], catalog)]
            evidence_links.extend(source_link(f"쿼리 {index}", match["repository"], catalog)
                                  for index, match in enumerate(matches, 1))
            rows.append(f"- {code(f'{method} {route}')} · {' · '.join(evidence_links)}")
        blocks.append("\n".join(rows))
    blocks.append("### 관련 마이그레이션")
    blocks.append("\n".join(f"- {source_link(code(Path(path).name), {'path': path}, catalog)}"
                            for path in table["migrations"]) or "이 테이블 이름을 명시한 SQL 파일 없음")
    return "\n\n".join(blocks)


def render(catalog, bundle, *, status="verified", verified_at=None):
    prose = json.loads(PROSE_PATH.read_text(encoding="utf-8"))
    if bundle["revision"] != catalog["revision"] or bundle["repository"] != catalog["repository"]:
        raise ValueError("Database bundle revision/repository disagrees with the catalog")
    sources = {row["path"] for row in bundle["sources"] if row["kind"] == "git" and "start_line" not in row}
    date = verified_at or bundle["collected_at"].split("T")[0]
    tables = catalog["tables"]
    counts = Counter(row["schema"] for row in tables.values())
    summary = prose["database"]
    rows = []
    for schema in catalog["schemas"]:
        role, owner, paths = prose["schemas"].get(schema, ("", "—", ()))
        name = f"[{code(schema)}]({FINDING})" if schema == "finding" else code(schema)
        rows.append((name, cited(role, paths, catalog, sources) if role else "—", owner, str(counts[schema])))
    overview = [
        frontmatter("데이터베이스", "플랫폼 데이터베이스의 스키마와 테이블 관계", catalog, status, date),
        cited(summary["text"], summary["sources"], catalog, sources),
        "## 스키마 목록",
        f"스키마 {len(catalog['schemas'])}개 · 테이블 {len(tables)}개 · SQL 마이그레이션 {len(catalog['migrations'])}개",
        grid(["스키마", "역할", "담당 기능·메뉴", "테이블 수"], rows),
        "## 스키마 사이의 연결",
        "화살표는 참조하는 스키마에서 참조를 받는 스키마로 향합니다. 숫자는 스키마 선언에서 확인한 외래 키 수입니다. 여러 열이 한 외래 키를 이루면 한 건으로 셉니다.",
        *cross_schema_diagrams(catalog),
    ]

    pilot = [table for table in tables.values() if table["schema"] == "finding"]
    relation_lines = ["direction LR", *(f'{table["name"]}["{table["name"]}"]' for table in pilot)]
    for table in pilot:
        unique_keys = [set(row["columns"]) for row in table["constraints"]
                       if row["kind"] in {"primary_key", "unique", "unique_index"} and row.get("columns") and not row.get("predicate")]
        required = {c["name"] for c in table["columns"] if c["not_null"]}
        for fk in table["foreign_keys"]:
            if fk["target_table"].startswith("finding."):
                parent = "||" if set(fk["columns"]) <= required else "|o"
                children = "o|" if any(key <= set(fk["columns"]) for key in unique_keys) else "o{"
                relation_lines.append(f'{fk["target_table"].split(".")[1]} {parent}..{children} {table["name"]} : 참조')

    finding = [
        frontmatter("Finding 스키마", "문제 기록과 댓글, 근거 하이라이트를 저장하는 테이블", catalog, status, date),
        cited(prose["schemas"]["finding"][0], prose["schemas"]["finding"][2], catalog, sources),
        "## 테이블 관계",
        diagram("erDiagram", "Finding 스키마 내부의 테이블 관계", relation_lines),
        "같은 스키마 안의 외래 키를 표시합니다. 다른 스키마와의 연결은 각 테이블의 ‘참조하는 테이블’과 ‘참조하는 쪽 테이블’에서 볼 수 있습니다.",
        "\n".join(f"- [{code(table['name'])}](#{table['name']})" for table in pilot),
        *(table_section(table, prose["finding_tables"].get(table["name"]), catalog, sources) for table in pilot),
        "## 확인 필요",
        *(cited(q["text"], q["sources"], catalog, sources) for q in prose["questions"]),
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
