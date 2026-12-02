"""Evidence selected by the page's parsed MDX and its bound snapshots."""

from collections import Counter, defaultdict
from itertools import accumulate
from urllib.parse import unquote, urlsplit

from scripts.source_refs import defining_git, git_fields
from scripts.validate_docs import (
    CLAIM_NODES, HEADING_TAGS, JSX_NODES, SOURCE_LINES, diagram_git_ref, literal_attributes, mdx_nodes, starts_claim,
)

from automation.collectors.bundle import vc
from automation.render import storybook_fields
from automation.verification import excerpt_hash


class PageSource:
    def __init__(self, text, parsed, *, jsx_headings=False):
        if "error" in parsed:
            raise ValueError(f"MDX evidence parse error: {parsed['error']}")
        self.fields = parsed["data"]
        self.tree = parsed["tree"]
        # micromark columns count UTF-16 code units. Offsets here index Python strings.
        self.lines = text.split("\n")
        self.lines = [line + "\n" for line in self.lines[:-1]] + self.lines[-1:]
        self.offsets = [0, *accumulate(map(len, self.lines))]
        self.text = text
        self.definitions = {}
        for node in mdx_nodes(self.tree):
            if node["type"] == "definition":
                self.definitions.setdefault(node["identifier"], (node["url"], node.get("title")))
        self.contexts = {}
        self.jsx_headings = jsx_headings
        self.index_context(self.tree, (), ())

    def index_context(self, node, path, headings, container=None):
        self.contexts[id(node)] = path, headings
        if node["type"] in CLAIM_NODES:
            container = node
        children = node.get("children", ())
        # Wrappers and container labels give otherwise identical occurrences different meaning.
        wrapper = (node.get("name"), node.get("attributes")) if node["type"] in JSX_NODES else None
        scope = vc.canonical_json_hash(wrapper) if wrapper else None
        label = next((child for child in children if child.get("name") == "summary"), None)
        if node["type"] in {"table", "listItem"} and children:
            label = children[0]
        label_text = self.resolved_text(label) if label is not None else None
        section_occurrences = Counter()
        for child in children:
            kind = child["type"]
            if kind == "definition":
                continue
            depth = child["depth"] if kind == "heading" else None
            if self.jsx_headings:
                # Inline JSX headings appear as a paragraph with one JSX child.
                nested = child.get("children", ())
                tag = nested[0].get("name") if kind == "paragraph" and len(nested) == 1 else child.get("name")
                if tag in HEADING_TAGS:
                    depth = int(tag[1])
            if depth is not None:
                headings = tuple(heading for heading in headings if heading[0] < depth)
            context = label_text if label is not child else None
            # A disclosure owns its evidence, but the enclosing row or item supplies its claim.
            enclosing_claim = (self.resolved_text(container)
                               if container is not None and child.get("name") == "details" else None)
            self.index_context(child, (*path, (kind, scope, context, enclosing_claim)), headings, container)
            if depth is not None:
                section = (depth, self.resolved_text(child))
                section_occurrences[headings, section] += 1
                headings = (*headings, (*section, section_occurrences[headings, section]))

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
                "EvidenceStatus", "SourceRef", "PropsTable", "StoryList", "LikeC4",
            }:
                yield claim or node, node
            for child in node.get("children", ()):
                yield from visit(child, claim)

        return visit(self.tree)

    def resolved_text(self, node):
        start, end = self.bounds(node)
        links = tuple(
            self.definitions.get(child["identifier"])
            for child in mdx_nodes(node) if child["type"] in {"linkReference", "imageReference"}
        )
        return self.text[start:end], links

    def claim_approvals(self):
        occurrences = defaultdict(list)
        for claim, node in self.elements():
            if node["name"] in {"EvidenceStatus", "SourceRef"} and literal_attributes(node).get("status") == "verified":
                identity = self.claim_identity(claim, node)
                occurrences[identity].append(id(node))
        # A changed duplicate count makes the corresponding occurrences ambiguous.
        return {
            node: (identity, index, len(nodes))
            for identity, nodes in occurrences.items() for index, node in enumerate(nodes)
        }

    def claim_identity(self, claim, node):
        offset = self.bounds(node)[0] - self.bounds(claim)[0]
        return self.contexts[id(node)], self.resolved_text(claim), offset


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


def diagram_evidence(attrs, resolver, repository, revision, blobs, *, relocate=None):
    model, view_id = attrs.get("model", "sample"), attrs["viewId"]
    label = f"LikeC4 {model}/{view_id}"
    if model not in resolver.diagram_models and not (resolver.models / model).is_dir():
        return [(label, None)]
    data = resolver.diagram_model(model)
    view = data["views"].get(view_id)
    if view is None:
        return [(label, None)]

    def structure(entry, *fields):
        return {key: value for key, value in entry.items() if key not in fields}

    nodes = view["nodes"]
    # LikeC4's underlying relationship IDs depend on the model's directory.
    # The published and candidate models live in different directories.
    edges = [
        dict(edge, relations=[structure(data["relations"][ref], "id") for ref in edge["relations"]])
        for edge in view["edges"]
    ]
    body = dict(structure(view, "hash", "sourcePath", "links", "nodes", "edges"),
                nodes=[structure(node, "links") for node in nodes], edges=edges)
    evidence = [(label, vc.canonical_json_hash(body))]
    for entry in (view, *nodes):
        for link in entry.get("links") or ():
            url = link["url"]
            location = f"{label} · {entry['id']} · {url}"
            identity = url
            parts = urlsplit(url)
            if (parts.hostname == "github.com"
                    and unquote(parts.path).lower().startswith(f"/{repository.lower()}/blob/")):
                try:
                    fields = diagram_git_ref(url)
                except ValueError:
                    evidence.append((location, None))
                    continue
                digest = git_identity(fields, blobs) if fields["rev"] == revision else None
                if digest is None:
                    evidence.append((location, None))
                    continue
                coordinate = fields
                if relocate:
                    # Align coordinates while retaining the base digest for comparison.
                    try:
                        coordinate = diagram_git_ref(relocate(url))
                    except ValueError:
                        pass
                identity = (repository.lower(), coordinate["path"], coordinate.get("lines"), digest, parts.query)
            evidence.append((location, (entry["id"], identity, vc.canonical_json_hash(structure(link, "url")))))
    return evidence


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
