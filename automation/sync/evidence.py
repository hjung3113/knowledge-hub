"""Pin the bytes eligible for drafting to the inspected bundle and snapshots."""

import hashlib
import json

from automation.collectors._git import split_lines_keepends
from automation.collectors.bundle import load_policy, vc
from automation.render import validate_shape
from automation.sync.artifacts import ATLAS, check_location, validate_impact, write_json
from automation.sync.inputs import unresolved_view_change
from automation.sync.pages import document_slug

ALLOWED = {"public", "externally_approved"}


class SourceDenied(ValueError):
    pass


class InputTooLarge(ValueError):
    pass


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(text):
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_impact(run_dir):
    path = run_dir / "impact.json"
    check_location(path)
    impact = vc.read_json(path)
    validate_impact(impact)
    return impact


def manifest_digest(impact):
    # Impact is the manifest: every excerpt's repository, revision, path or
    # typed locator, line range and byte hash are recorded on both sides.
    return vc.canonical_json_hash(impact)


def verify_manifest(impact, expected):
    if not expected or manifest_digest(impact) != expected:
        raise ValueError("inspect manifest digest does not match")


def fresh_evidence(run_dir, root, impact, expected):
    verify_manifest(read_impact(run_dir), expected)
    return Evidence(run_dir, root, impact)


def snapshot_directory(run_dir, impact, side):
    suffix = ATLAS / "snapshots" / impact["repository"].split("/")[1]
    return run_dir / ("tree" if side == "new" else "base") / suffix


def source_key(source):
    return tuple(source[field] for field in vc.SNAPSHOT_TYPES[source["kind"]][4])


def excerpt(locator, blobs, snapshots):
    if locator["kind"] == "git":
        blob = blobs[locator["path"]]
        if blob.is_binary or blob.is_symlink:
            return None
        data = blob.data
        if "start_line" in locator:
            start = locator["start_line"]
            data = b"".join(split_lines_keepends(data)[start - 1:locator.get("end_line", start)])
        try:
            return data.decode("utf-8")
        except UnicodeError:
            return None
    return canonical_json(snapshots[locator["kind"]]["entries"][source_key(locator)])


def write_excerpts(run_dir, doc, before, after, base_blobs, head_blobs):
    changed = [{
        "ref": source["ref"],
        "base": excerpt(source["old"], base_blobs, before),
        "head": excerpt(source["new"], head_blobs, after),
    } for source in doc["sources"] if source["classification"] == "changed"]
    write_json(run_dir / "excerpts" / f"{document_slug(doc['doc_id'])}.json", changed)


def bundles_in(run_dir, impact):
    directory = run_dir / "tree" / ATLAS / "bundles"
    check_location(directory, directory=True)
    bundles = {}
    for path in sorted(directory.glob("*.json")):
        check_location(path)
        bundle = vc.read_json(path)
        validate_shape(bundle, "source_bundle")
        doc_id = bundle["target_doc_id"]
        if doc_id in bundles:
            raise ValueError("duplicate inspected bundle")
        bundles[doc_id] = bundle
    if set(bundles) != {doc["doc_id"] for doc in impact["documents"]}:
        raise ValueError("inspected bundles do not match impact")
    if len({document_slug(doc_id) for doc_id in bundles}) != len(bundles):
        raise ValueError("inspected document slugs collide")
    return bundles


class Evidence:
    def __init__(self, run_dir, root, impact):
        self.run_dir = run_dir
        self.impact = impact
        _, self.policy = load_policy(root / "automation/policy/sources.json")
        self.snapshots = {}

    def snapshot_entry(self, locator, side):
        kind = locator["kind"]
        if kind not in vc.SNAPSHOT_TYPES:
            raise ValueError("unsupported snapshot kind")
        key = side, kind
        if key not in self.snapshots:
            directory = snapshot_directory(self.run_dir, self.impact, side)
            path = directory / vc.SNAPSHOT_TYPES[kind][0]
            check_location(path)
            snapshot = vc.read_snapshot(directory, kind)
            revision = self.impact["head" if side == "new" else "base"]
            if snapshot.repository.lower() != self.impact["repository"].lower() or snapshot.revision != revision:
                raise ValueError("snapshot does not match impact")
            self.snapshots[key] = snapshot
        snapshot = self.snapshots[key]
        entry = snapshot.entries[source_key(locator)]
        result = vc.ValidationResult()
        filename = vc.SNAPSHOT_TYPES[kind][0]
        if kind == "git":
            valid = vc._validate_git_source(locator, "source", filename, entry, result)
        else:
            valid = vc._validate_typed_source(locator, "source", filename, snapshot, entry, result)
        if not valid:
            raise ValueError("snapshot evidence drift")
        return entry

    def validate_bundle(self, doc, bundle):
        if bundle["revision"] != self.impact["head"] or bundle["repository"] != self.impact["repository"]:
            raise ValueError("bundle coordinates do not match impact")
        classifications = {self.policy.get(vc.repository_key(item["repository"])) for item in bundle["sources"]}
        if not classifications <= ALLOWED or not vc.may_send_to_external_provider(bundle):
            raise SourceDenied("source_denied")
        sensitivity = "externally_approved" if "externally_approved" in classifications else "public"
        changes = [(source["old"], source["new"]) for source in doc["sources"]]
        changes.extend((None, dict(source, repository=bundle["repository"], revision=bundle["revision"]))
                       for source in doc.get("added_sources", ()))
        if [item["ref"] for item in bundle["sources"]] != [new["ref"] for _, new in changes]:
            raise ValueError("bundle refs do not match impact")
        for source, (old, new) in zip(bundle["sources"], changes, strict=True):
            classification = self.policy.get(vc.repository_key(source["repository"]))
            if source["classification"] != classification:
                raise SourceDenied("source_denied")
            if {key: value for key, value in source.items() if key != "classification"} != new:
                raise ValueError("bundle source does not match impact")
            if old is not None:
                self.snapshot_entry(old, "old")
            self.snapshot_entry(new, "new")
            if source["kind"] == "db_view" and unresolved_view_change(
                source, self.snapshots["new", "db_view"].unresolved_view_changes,
                self.snapshots["old", "db_view"].unresolved_view_changes,
            ):
                raise ValueError("unresolved view change")
        return sensitivity

    def checked_payload(self, doc, bundle, build):
        sensitivity = self.validate_bundle(doc, bundle)
        return build(self, doc, bundle), sensitivity

    def payload(self, doc, bundle):
        path = self.run_dir / "excerpts" / f"{document_slug(doc['doc_id'])}.json"
        check_location(path)
        excerpts = vc.read_json(path)
        changed = [item for item in doc["sources"] if item["classification"] == "changed"]
        if not isinstance(excerpts, list) or len(excerpts) != len(changed):
            raise ValueError("invalid excerpt set")
        sources = []
        for item, change in zip(excerpts, changed, strict=True):
            if not isinstance(item, dict) or set(item) != {"ref", "base", "head"} or item["ref"] != change["ref"]:
                raise ValueError("excerpt does not match impact")
            cited = dict(ref=item["ref"])
            for coordinate, side in (("base", "old"), ("head", "new")):
                text, locator = item[coordinate], change[side]
                if not isinstance(text, str) or digest(text) != locator["content_hash"]:
                    raise ValueError("excerpt bytes do not match inspected hash")
                cited[coordinate] = {"locator": locator["locator"], "text": text}
            sources.append(cited)
        payload = {
            "doc_id": doc["doc_id"], "bundle_id": bundle["bundle_id"], "source_revision": bundle["revision"],
            "source_repository": bundle["repository"], "base_revision": self.impact["base"],
            "untrusted_changed_sources": sources,
            "unchanged_locators": [
                {"ref": item["ref"], "locator": item["new"]["locator"]}
                for item in doc["sources"] if item["classification"] != "changed"
            ],
        }
        if added_refs := {source["ref"] for source in doc.get("added_sources", ())}:
            payload["untrusted_added_sources"] = [
                {"ref": source["ref"], "head": {"locator": source["locator"],
                                                "text": canonical_json(self.snapshot_entry(source, "new"))}}
                for source in bundle["sources"] if source["ref"] in added_refs
            ]
        return payload
