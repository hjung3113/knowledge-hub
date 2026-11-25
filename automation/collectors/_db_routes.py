"""Trace pinned route registrations and normalize their database operations."""

import json
from pathlib import Path
import re
import subprocess

from ._db_migrations import IDENT as SQL_IDENTIFIER
from ._sql_views import _mask_sql

MODULE_ROOT = "apps/platform-api/src/modules/"
TRACE_INPUT = re.compile(
    r"apps/platform-api/src/(?:modules|db|lib|middleware)/(?!(?:[^/]+/)*__tests__/)(?!.*\.test\.ts$).+\.ts",
)
SQL_OPERATION = re.compile(
    rf"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+({SQL_IDENTIFIER})\s*\.\s*({SQL_IDENTIFIER})(?![\w$.])|\"(?:[^\"]|\"\")*\"", re.I,
)


def sql_operation_tables(sql, views):
    """Find qualified relations in SQL operation positions outside strings and comments."""
    for match in SQL_OPERATION.finditer(_mask_sql(sql)[0]):
        if match[1] is None:
            continue
        key = ".".join(part[1:-1].replace('""', '"') if part.startswith('"') else part.lower()
                       for part in match.groups())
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
                    "chain": entry["chain"], "operation": operation,
                })
        if seen:
            traced += 1
            for reason in outcome["limits"]:
                partial[reason] = partial.get(reason, 0) + 1
        else:
            reason = outcome["status"] or (
                "unresolved_call_or_branch" if outcome["limits"] else "no_table_operation"
            )
            skipped[reason] = skipped.get(reason, 0) + 1
    catalog["route_trace"] = {"total": len(routes), "traced": traced, "skipped": skipped, "partial": partial}
