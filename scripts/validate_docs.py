#!/usr/bin/env python3
"""Offline P0 checks for the Fumadocs MDX sources (stdlib only)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MDX_ROOT = ROOT / "apps" / "docs" / "content" / "docs"
SCHEMA = ROOT / "apps" / "agent" / "contracts" / "doc_proposal.schema.json"

LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
TITLE = re.compile(r"^title:\s*\S", re.MULTILINE)


def validate_frontmatter(text: str) -> list[str]:
    """Return issues with a simple YAML frontmatter envelope."""
    if not text.startswith("---\n"):
        return ["missing opening YAML frontmatter"]
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        return ["missing closing YAML frontmatter"]
    if not TITLE.search(parts[0]):
        return ["missing nonempty title in frontmatter"]
    return []


def target_exists(href: str, page: Path, root: Path = MDX_ROOT) -> bool:
    """Resolve only local MDX navigation links, not remote URLs."""
    cleaned = href.split("#", 1)[0].split("?", 1)[0]
    if not cleaned or cleaned.startswith(("http://", "https://", "mailto:", "#")):
        return True

    if cleaned.startswith("/docs"):
        if cleaned != "/docs" and not cleaned.startswith("/docs/"):
            return False
        slug = cleaned.removeprefix("/docs").strip("/")
        base = root / slug
    elif cleaned.startswith("/"):
        # Non-doc application URLs are outside this offline checker.
        return True
    else:
        base = page.parent / cleaned

    candidates = [base, base.with_suffix(".mdx"), base / "index.mdx"]
    return any(candidate.is_file() and candidate.resolve().is_relative_to(root.resolve()) for candidate in candidates)


def validate_page(page: Path, root: Path = MDX_ROOT) -> list[str]:
    text = page.read_text(encoding="utf-8")
    issues = validate_frontmatter(text)

    # This P0 portal intentionally uses Markdown only; generated JSX is gated later.
    forbidden = ("<script", "javascript:", "\nimport ", "\nexport ")
    if any(word in text.lower() for word in forbidden):
        issues.append("unsafe/incompatible raw MDX content")

    for href in LINK.findall(text):
        if not target_exists(href, page, root):
            issues.append(f"missing local link target: {href}")
    return issues


def validate(root: Path = MDX_ROOT, schema: Path = SCHEMA) -> list[str]:
    issues: list[str] = []
    if not root.is_dir():
        return [f"missing docs root: {root}"]

    pages = sorted(root.rglob("*.mdx"))
    if not pages:
        issues.append("no MDX pages found")
    for page in pages:
        issues.extend(f"{page.relative_to(root)}: {issue}" for issue in validate_page(page, root))

    try:
        proposal_schema = json.loads(schema.read_text(encoding="utf-8"))
        required = set(proposal_schema["required"])
        if not {"doc_id", "sections", "source_revision", "review_required"}.issubset(required):
            issues.append("proposal schema missing mandatory gates")
    except (FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        issues.append(f"invalid schema: {exc}")

    for meta in root.rglob("meta.json"):
        try:
            json.loads(meta.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            issues.append(f"invalid navigation {meta}: {exc}")
    return issues


if __name__ == "__main__":
    errors = validate()
    if errors:
        print("Documentation checks FAILED:")
        for error in errors:
            print(f"- {error}")
        sys.exit(1)
    print("Documentation checks passed (offline P0 gates only).")

