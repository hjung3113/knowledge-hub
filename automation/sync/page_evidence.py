"""Evidence selected by the page's parsed MDX and its bound snapshots."""

from collections import defaultdict
from itertools import accumulate

from scripts.source_refs import defining_git, git_fields
from scripts.validate_docs import JSX_NODES, SOURCE_LINES, literal_attributes, starts_claim

from automation.collectors.bundle import vc
from automation.render import storybook_fields
from automation.verification import excerpt_hash


class PageSource:
    def __init__(self, text, parsed):
        if "error" in parsed:
            raise ValueError(f"MDX evidence parse error: {parsed['error']}")
        self.fields = parsed["data"]
        self.tree = parsed["tree"]
        # micromark columns count UTF-16 code units. Offsets here index Python strings.
        self.lines = text.split("\n")
        self.lines = [line + "\n" for line in self.lines[:-1]] + self.lines[-1:]
        self.offsets = [0, *accumulate(map(len, self.lines))]
        self.text = text

    def offset(self, line, column):
        start = self.offsets[line - 1]
        if column == 1:
            return start
        prefix = self.lines[line - 1].encode("utf-16-le")[:2 * (column - 1)]
        return start + len(prefix.decode("utf-16-le"))

    def bounds(self, node):
        return (self.offset(node["line"], node["column"]), self.offset(node["endLine"], node["endColumn"]))

    def elements(self):
        def visit(node, claim=None):
            if starts_claim(node) or (claim is None and node["type"] == "paragraph"):
                claim = node
            if node["type"] in JSX_NODES and node.get("name") in {
                "EvidenceStatus", "SourceRef", "PropsTable", "StoryList",
            }:
                yield claim or node, node
            for child in node.get("children", ()):
                yield from visit(child, claim)

        return visit(self.tree)

    def claim_text(self, node):
        start, end = self.bounds(node)
        return self.text[start:end]


def citation_label(fields):
    if fields["kind"] == "storybook":
        return fields["storyId"]
    return fields["path"] + ("#" + fields["lines"] if "lines" in fields else "")


def git_identity(fields, blobs):
    blob = blobs.get(fields["path"])
    if blob is None or blob.is_symlink:
        return None
    if "lines" not in fields:
        return blob.sha256
    match = SOURCE_LINES.fullmatch(fields["lines"])
    if not match or blob.is_binary:
        return None
    try:
        return excerpt_hash(blob.data, int(match[1]), int(match[2]) if match[2] else None)
    except ValueError:
        return None


def citation_identity(fields, blobs, sources):
    if fields["kind"] == "git":
        return git_identity(fields, blobs)
    match = next((source for source in sources if source["kind"] == "storybook"
                  and storybook_fields(source) == {key: value for key, value in fields.items() if key != "status"}), None)
    if match:
        return fields["rev"], match["content_hash"]
    return None


def catalog_evidence(source, snapshots, blobs):
    """Compare typed claim data and the defining excerpt when a snapshot gives one."""
    if source["kind"] == "storybook":
        return source.get("observed_revision", source["revision"]), source["content_hash"]
    defining = defining_git(source)
    if defining is None:
        return source["content_hash"]
    kind = source["kind"]
    key = tuple(source[field] for field in vc.SNAPSHOT_TYPES[kind][4])
    entry = snapshots[kind]["entries"][key]
    if (digest := git_identity(git_fields(defining), blobs)) is None:
        return None
    return snapshot_content(entry), digest


def snapshot_content(entry):
    content = {key: value for key, value in entry.items()
               if key not in {"file", "line", "start_line", "end_line", "locator"}}
    if "variants" in content:
        content["variants"] = [{k: v for k, v in row.items() if k != "line"} for row in content["variants"]]
    return vc.canonical_json_hash(content)


def rendered_evidence(tag, attrs, resolver, bundle, blobs):
    """Resolve the same rows and references the docs gate checks for the component."""
    label = attrs["title"] if tag == "StoryList" else attrs["component"]
    if not bundle:
        return [(label, None)]
    sources = bundle["sources"]
    page = {"source_revision": bundle["revision"]}
    if tag == "StoryList":
        evidence = []
        try:
            refs = list(resolver.story_refs(label))
        except (FileNotFoundError, ValueError):
            return [(label, None)]
        for fields in refs:
            evidence.append((citation_label(fields), citation_identity(fields, blobs, sources)))
        return evidence
    component = label
    try:
        refs = list(resolver.component_refs(component))
    except (FileNotFoundError, ValueError):
        return [(component, None)]
    data = resolver.component_props
    meta = next(entry for entry in data["components"] if entry["name"] == component)
    evidence = [(component, (meta["package"], meta["props_type"], tuple(meta["inherited"])))]
    props = {entry["prop"]: entry for entry in data["props"] if entry["component"] == component}
    for fields in refs:
        citation = citation_label(fields) if fields["kind"] == "git" else f"{component}.{fields['prop']}"
        try:
            resolver.check_rendered_ref(fields, page, sources)
        except (FileNotFoundError, ValueError):
            evidence.append((citation, None))
            continue
        if fields["kind"] == "git":
            evidence.append((citation, git_identity(fields, blobs)))
        else:
            evidence.append((citation, snapshot_content(props[fields["prop"]])))
    return evidence
