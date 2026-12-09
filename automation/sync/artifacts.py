"""Shared impact schema validation and artifact path policy."""

import hashlib
import re
import stat
from pathlib import Path

from automation.collectors.bundle import vc
from automation.collectors.db_schema import is_database_input
from automation.collectors.snapshot import dump_json
from automation.render import validate_shape

ATLAS = Path("atlas")
PLATFORM_MODEL = ATLAS / "models/platform/platform.c4"
CONTENT = Path("apps/docs/content/docs")
JOURNAL_RESULTS = Path("journal/results")
JOURNAL_RESULT_NAME = re.compile(r"(?:credit-)?[0-9a-f]{64}-[0-9a-f]{64}\.(?:proposal|review)\.json")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(value), encoding="utf-8")


def input_hash(impact):
    hashes = [
        (doc["doc_id"], source["ref"], source["new"]["content_hash"] if source["new"] else None)
        for doc in impact["documents"]
        for source in doc["sources"]
    ]
    hashes.extend(
        (doc["doc_id"], source["ref"], source["content_hash"])
        for doc in impact["documents"]
        for source in doc.get("added_sources", ())
    )
    return vc.canonical_json_hash(dict(base=impact["base"], head=impact["head"], sources=sorted(hashes)))


REF_SEPARATORS = re.compile(r"[^a-z0-9]+")


def prop_ref(component, prop):
    """Derive a schema-safe, bounded ref (`[a-z0-9]` words joined by `-`) for any TypeScript prop identifier."""
    parts = [REF_SEPARATORS.sub("-", name.lower()).strip("-") for name in (component, prop)]
    ref = "-".join(["prop", *parts])
    if all(parts) and len(ref) <= 200:
        return ref
    # No ASCII word survives (`$`, `__`, `이름`) or the ref is too long: use a bounded digest of the identity.
    digest = hashlib.sha256(f"{component}.{prop}".encode()).hexdigest()[:16]
    return f"prop-{parts[0][:100].strip('-') or 'component'}-x{digest}"


def document_decision(sources, additions):
    states = {source["classification"] for source in sources}
    if "missing" in states:
        return "hold"
    return "review" if "changed" in states or additions else "unaffected"


def database_input_changes(impact):
    if not any(doc["doc_id"] == "server-data/database" for doc in impact["documents"]):
        return []
    return sorted({change[side] for change in impact["changed_paths"]
                   for side in ("old_path", "new_path") if is_database_input(change.get(side))})


def batch_decision(impact):
    decisions = {doc["decision"] for doc in impact["documents"]}
    if "hold" in decisions:
        return "hold"
    if "review" in decisions or database_input_changes(impact):
        return "publish"
    return "skip"


def validate_impact(impact):
    validate_shape(impact, "sync_impact")
    validate_impact_semantics(impact)


def validate_impact_semantics(impact):
    """Check relationships and the input hash after schema validation."""
    documents = impact["documents"]
    ids = [doc["doc_id"] for doc in documents]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate impact document")
    for doc in documents:
        additions = doc.get("added_sources", [])
        refs = [source["ref"] for source in (*doc["sources"], *additions)]
        if len(set(refs)) != len(refs):
            raise ValueError("duplicate impact source")
        if document_decision(doc["sources"], additions) != doc["decision"]:
            raise ValueError("impact document decision disagrees with sources")
        if additions:
            cited = {(source["old"]["component"], source["old"]["prop"])
                     for source in doc["sources"] if source["kind"] == "component_prop"}
            components = {component for component, _ in cited}
            keys = [(source["component"], source["prop"]) for source in additions]
            if keys != sorted(set(keys)) or any(component not in components or (component, prop) in cited
                                                for component, prop in keys):
                raise ValueError("invalid added component prop identities")
            if any(source["ref"] != prop_ref(source["component"], source["prop"]) for source in additions):
                raise ValueError("invalid added component prop ref")
        for source in doc["sources"]:
            if "hold_reason" in source and (source["kind"], source["classification"]) != ("db_view", "missing"):
                raise ValueError("impact view hold reason requires missing view evidence")
            for side, revision in (("old", impact["base"]), ("new", impact["head"])):
                locator = source[side]
                if locator is not None and (locator["revision"] != revision
                        or locator["repository"] != impact["repository"]
                        or locator["ref"] != source["ref"] or locator["kind"] != source["kind"]):
                    raise ValueError("impact source locator identity disagrees with input")
                if locator is not None:
                    if source["kind"] == "storybook":
                        if locator.get("observed_revision", revision) != impact["storybook"]["observed_revision"]:
                            raise ValueError("impact source observed revision disagrees with Storybook observation")
                    elif "observed_revision" in locator:
                        raise ValueError("impact observed revision requires a Storybook source")
            before, after = source["old"], source["new"]
            state = "missing" if after is None else (
                "changed" if after["content_hash"] != before["content_hash"] else
                "moved" if after["locator"] != before["locator"] else "unchanged"
            )
            if state != source["classification"]:
                raise ValueError("impact source classification disagrees with locators")
    expected = batch_decision(impact)
    if impact["decision"] != expected or impact["input_hash"] != input_hash(impact):
        raise ValueError("impact decision or input hash disagrees with inputs")
    if expected != "publish" and impact["remove_paths"]:
        raise ValueError("non-publish impact requests file removals")


def managed_directory(relative):
    parts = relative.parts
    roots = [ATLAS / name for name in ("snapshots", "specs", "bundles", "catalog", "proposals")] + [CONTENT]
    if relative in (JOURNAL_RESULTS.parent, JOURNAL_RESULTS, ATLAS / "db"):
        return True
    if parts and relative in PLATFORM_MODEL.parents:
        return True
    return bool(parts) and valid_segments(relative) and any(
        relative.is_relative_to(root) or root.is_relative_to(relative) for root in roots
    )


def valid_segments(relative):
    return not relative.is_absolute() and all(
        not part.startswith(".") and not re.search(r"[\\:\x00-\x1f\x7f]", part)
        for part in relative.parts
    )


def managed_path(relative):
    if not valid_segments(relative):
        return False
    if relative.parent == JOURNAL_RESULTS:
        return bool(JOURNAL_RESULT_NAME.fullmatch(relative.name))
    if relative in (ATLAS / "db/catalog.json", PLATFORM_MODEL):
        return True
    if relative.is_relative_to(ATLAS):
        return (len(relative.parts) >= 3 and relative.parts[1] in {"snapshots", "specs", "bundles", "catalog", "proposals"}
                and relative.suffix == ".json")
    return relative.is_relative_to(CONTENT) and (
        relative.suffix == ".mdx" or relative.name == "meta.json"
    )


def checked_relative(value):
    relative = Path(value)
    if value != relative.as_posix() or not managed_path(relative):
        raise ValueError(f"unmanaged artifact path: {value!r}")
    return relative


def check_location(path, *, allow_missing=False, directory=False):
    for parent in (*reversed(path.parents), path):
        try:
            mode = parent.lstat().st_mode
        except FileNotFoundError:
            if allow_missing:
                return
            raise
        if stat.S_ISLNK(mode):
            raise ValueError(f"symlink refused: {parent}")
        if parent != path or directory:
            if not stat.S_ISDIR(mode):
                raise ValueError(f"expected directory: {parent}")
        elif not stat.S_ISREG(mode):
            raise ValueError(f"expected regular file: {path}")
