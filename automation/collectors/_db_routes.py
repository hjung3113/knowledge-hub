"""Trace pinned route registrations and normalize their database operations."""

import json
from pathlib import Path
import re
import subprocess

from ._db_migrations import IDENT as SQL_IDENTIFIER
from ._sql_views import _mask_sql

MODULE_ROOT = "apps/platform-api/src/modules/"
TRACE_INPUT = re.compile(
    r"(?:apps/platform-api/src/(?:(?:index|server)\.ts|(?:modules|db|lib|middleware)/"
    r"(?!(?:[^/]+/)*__tests__/)(?!.*\.test\.ts$).+\.ts)"
    r"|packages/sdk/contract-schemas/src/[^/]+\.ts)",
)
SQL_TOKEN = re.compile(rf"{SQL_IDENTIFIER}|[^\s]", re.I)
SQL_NAME = re.compile(SQL_IDENTIFIER, re.I)

# Use the relevant wiring at these factory steps. The following chain step
# still cites the implementation that reaches the table.
FACTORY_ANCHORS = {
    ("dashboard", "dashboard/service.ts"): (
        "function createRecoveryReader(", "return { list, detail, patchPresentation, history };",
    ),
    ("platform", "voc/read-service.ts"): (
        "export function createVocReadService(", "const detailReaders = createVocDetailReaders(deps);",
    ),
    ("task", "findings/record.ts"): (
        "export function createFindingRecord(", "linkTask,",
    ),
}


def route_chain(chain, schema, files):
    for step in chain:
        path = step["path"]
        selector = FACTORY_ANCHORS.get((schema, path.removeprefix(MODULE_ROOT)))
        if selector:
            opening, anchor = selector
            first, last = step["line"], step["end_line"]
            lines = files[path].split("\n")[first - 1:last]
            if lines and lines[0].lstrip().startswith(opening):
                matches = [line for line, text in enumerate(lines, first) if text.strip() == anchor]
                if len(matches) == 1:
                    step = dict(path=path, line=matches[0], end_line=matches[0])
        yield step


def sql_operation_tables(sql, views):
    """Read qualified relations in recognized PostgreSQL statement positions."""
    tokens = SQL_TOKEN.findall(_mask_sql(sql)[0])
    words = [token.upper() for token in tokens]
    # Each parenthesis starts a fresh scope. FROM in a function expression
    # (e.g. EXTRACT or SUBSTRING) has no SELECT or DELETE in that scope.
    commands = [None]
    for index, word in enumerate(words):
        prev = words[index - 1] if index else None
        command = commands[-1]
        if word == "(":
            commands.append(None)
            continue
        if word == ")":
            if len(commands) > 1:
                commands.pop()
            continue
        if word == ";":
            commands = [None]
            continue
        if word in {"SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "TABLE", "TRUNCATE"}:
            if command is None and prev in {None, "(", ")", ";", "ALL", "UNION", "INTERSECT", "EXCEPT"}:
                commands[-1] = word
                relation = word in {"UPDATE", "TABLE", "TRUNCATE"}
            else:
                relation = word == "TABLE" and command == "TRUNCATE" and prev == "TRUNCATE"
        else:
            relation = (
                (word == "FROM" and command in {"SELECT", "UPDATE", "DELETE", "INSERT"}
                 and not (prev == "DISTINCT" and
                          (words[index - 3:index] == ["IS", "NOT", "DISTINCT"]
                           or words[index - 2:index] == ["IS", "DISTINCT"])))
                or (word == "JOIN" and command in {"SELECT", "UPDATE", "DELETE", "INSERT"})
                or (word == "INTO" and prev in {"INSERT", "MERGE"})
                or (word == "USING" and command in {"DELETE", "MERGE"})
            )
        if not relation:
            continue
        parts = tokens[index + 1:index + 4]
        if (len(parts) != 3 or parts[1] != "." or not all(SQL_NAME.fullmatch(part) for part in parts[::2])
                or words[index + 4:index + 5] == ["."]
                or words[index + 4:index + 5] == ["("] and word != "INTO"):
            continue
        if word == "TRUNCATE" and parts[0].upper() == "TABLE":
            continue
        key = ".".join(part[1:-1].replace('""', '"') if part.startswith('"') else part.lower()
                       for part in parts[::2])
        yield views.get(key, key)


def trace_routes(catalog, routes, files):
    tables = catalog["tables"]
    views = {view: definition["table"] for view, definition in catalog.get("views", {}).items()}
    script = Path(__file__).with_suffix(".mjs")
    result = subprocess.run(
        ["node", str(script)],
        input=json.dumps({"files": files, "routes": routes,
                          "tables": [[row["path"], row["symbol"], key]
                                     for key, row in tables.items() if row["symbol"]]}),
        capture_output=True, encoding="utf-8",
    )
    if result.returncode:
        raise ValueError(f"TypeScript route analysis failed: {result.stderr.strip().splitlines()[0] if result.stderr else result.returncode}")
    outcomes = json.loads(result.stdout)
    traced = 0
    skipped = {}
    partial = {}
    for route, outcome in zip(routes, outcomes, strict=True):
        start, end = route["start_line"], route["end_line"]
        seen = set()
        for entry in outcome["operations"]:
            operation = entry["operation"]
            keys = ([entry["table"]] if "table" in entry else sql_operation_tables(entry["sql"], views))
            for key in keys:
                identity = (key, operation["path"], operation["line"], operation["end_line"])
                if key not in tables or identity in seen:
                    continue
                seen.add(identity)
                tables[key]["apis"].append({
                    "method": route["method"], "route": route["path"],
                    "handler": dict(path=route["file"], line=start, end_line=end),
                    "chain": list(route_chain(entry["chain"], key.split(".")[0], files)),
                    "operation": operation,
                })
        if seen:
            traced += 1
            for reason in outcome["limits"]:
                partial[reason] = partial.get(reason, 0) + 1
        else:
            limits = outcome["limits"]
            # A mount that ran out of setup steps must stay visible even when
            # that also left the handler's calls unresolved. Menu ports and
            # out-of-module registrations are excluded on purpose; a setup
            # limit must not relabel them.
            status = outcome["status"]
            reason = (
                status if status in {"menu_dispatch", "outside_modules"}
                else "analysis_budget" if "analysis_budget" in limits
                else status or (
                    "unresolved_call_or_branch" if limits else "no_table_operation"
                )
            )
            skipped[reason] = skipped.get(reason, 0) + 1
    catalog["route_trace"] = {"total": len(routes), "traced": traced, "skipped": skipped, "partial": partial}
