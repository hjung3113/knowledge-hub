import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_contracts import (  # noqa: E402
    FIXTURES,
    ROOT,
    SNAPSHOTS,
    may_send_to_external_provider,
    proposal_hash,
    validate_contracts,
)


class ContractChecksTests(unittest.TestCase):
    def setUp(self):
        self.documents = {
            "bundle": FIXTURES / "bundle.json",
            "proposal": FIXTURES / "proposal.json",
            "verdict": FIXTURES / "verdict.json",
            "catalog": FIXTURES / "catalog.json",
            "journal": FIXTURES / "journal.jsonl",
        }

    def test_valid_fixtures(self):
        result = validate_contracts(**self.documents)
        self.assertEqual(result.issues, [])
        self.assertEqual(result.verdict_status, "structurally_valid_only")
        self.assertEqual(result.unchecked, [
            "bundle source git-endpoints (git): locator not checked offline",
            "bundle source git-table (git): locator not checked offline",
        ])

    def test_negative_fixtures_fail_only_for_the_intended_reason(self):
        cases = {
            "bundle-fabricated-story.json": "storybook ID absent",
            "bundle-missing-endpoint.json": "endpoint ID absent",
            "bundle-missing-table.json": "db_table ID absent",
            "bundle-snapshot-revision.json": "snapshot revision does not match source revision",
            "proposal-unresolved-ref.json": "proposal sections.0.claims.0.source_refs.0: unresolved source ref",
            "proposal-changed-claim.json": "verdict: proposal_hash does not match proposal",
            "verdict-missing-proposal-hash.json": "verdict <root>: schema violation (required)",
            "catalog-node-evidence-revision.json": "catalog item story-node: verified status requires evidence resolved offline",
            "catalog-edge-evidence-revision.json": "catalog item inferred-edge: verified status requires evidence resolved offline",
            "proposal-revision.json": "proposal: source_revision does not match bundle revision",
            "proposal-provider-usage.json": "proposal <property>: schema violation (additionalProperties)",
            "catalog-unresolved-ref.json": "catalog item inferred-edge evidence_refs.0: unresolved source ref",
            "catalog-no-evidence.json": "catalog edges.1.evidence_refs: schema violation (minItems)",
            "catalog-null-verified-at.json": "catalog edges.1.verified_at: schema violation (type)",
            "catalog-missing-node.json": "catalog item inferred-edge: missing to node missing-node",
            "catalog-duplicate-id.json": "catalog item story-node: duplicate catalog ID",
            "verdict-model-approval.json": "verdict reviewer.kind: schema violation (const)",
            "journal-raw-text.jsonl": "journal:1 <property>: schema violation (additionalProperties)",
        }
        for filename, message in cases.items():
            with self.subTest(filename=filename):
                kind = filename.split("-", 1)[0]
                documents = {"bundle": self.documents["bundle"]}
                if kind == "verdict":
                    documents["proposal"] = self.documents["proposal"]
                if filename == "proposal-changed-claim.json":
                    documents["verdict"] = self.documents["verdict"]
                documents[kind] = FIXTURES / "invalid" / filename
                result = validate_contracts(**documents)
                self.assertEqual(len(result.issues), 1, result.issues)
                self.assertIn(message, result.issues[0])

    def test_cli_fails_with_one_issue_for_a_bad_contract(self):
        process = subprocess.run(
            [sys.executable, str(ROOT / "scripts/validate_contracts.py"),
             "--bundle", str(FIXTURES / "invalid/bundle-missing-table.json"),
             "--snapshots", str(SNAPSHOTS)],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(process.returncode, 1)
        self.assertEqual(len(process.stderr.splitlines()), 1)
        self.assertIn("db_table ID absent", process.stderr)

    def test_external_provider_requires_all_sources_to_be_approved(self):
        first = {"classification": "public"}
        self.assertTrue(may_send_to_external_provider({"sources": [first, {"classification": "externally_approved"}]}))
        self.assertFalse(may_send_to_external_provider({"sources": []}))
        for classification in ("unknown", "internal_only", "restricted", None):
            with self.subTest(classification=classification):
                sources = [first, {"classification": classification}]
                self.assertFalse(may_send_to_external_provider({"sources": sources}))

    def test_verified_catalog_requires_snapshot_checked_evidence(self):
        catalog = json.loads(self.documents["catalog"].read_text())
        edge = catalog["edges"][1]
        edge.update(status="verified", verified_at="2026-11-25T00:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            for ref in ("missing-ref", "git-endpoints", "story"):
                with self.subTest(ref=ref):
                    edge["evidence_refs"] = [ref]
                    path.write_text(json.dumps(catalog))
                    bundle = (
                        FIXTURES / "invalid/bundle-fabricated-story.json"
                        if ref == "story" else self.documents["bundle"]
                    )
                    issues = validate_contracts(bundle, catalog=path).issues
                    self.assertIn(
                        "catalog item inferred-edge: verified status requires evidence resolved offline at the item's repository and revision",
                        issues,
                    )

    def test_verified_edge_rejects_blocked_endpoint(self):
        catalog = json.loads(self.documents["catalog"].read_text())
        node = catalog["nodes"][0]
        node.update(status="blocked", reason="Test data", verified_at=None)
        catalog["edges"][1].update(
            status="verified", evidence_refs=["endpoint"], verified_at="2026-11-25T00:00:00Z"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(json.dumps(catalog))
            result = validate_contracts(self.documents["bundle"], catalog=path)
        self.assertEqual(result.issues, ["catalog item inferred-edge: verified edge has blocked from node story-node"])

    def test_timestamp_format_is_checked_with_the_pinned_dependencies(self):
        catalog = json.loads(self.documents["catalog"].read_text())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            for value in ("2026-02-30T00:00:00Z", "2026-11-25T00:00:00", "2026-11-25T00:00:00+00:60"):
                with self.subTest(value=value):
                    catalog["nodes"][0]["verified_at"] = value
                    path.write_text(json.dumps(catalog))
                    result = validate_contracts(self.documents["bundle"], catalog=path)
                    self.assertTrue(any("schema violation (format)" in issue for issue in result.issues))

    def test_journal_checks_every_line_without_echoing_values(self):
        valid = self.documents["journal"].read_text()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "journal.jsonl"
            path.write_text(valid + '{"private test text": "source sample"}\n' + "invalid text\n" + valid)
            issues = validate_contracts(self.documents["bundle"], journal=path).issues
        self.assertIn("journal:2 <property>: schema violation (additionalProperties)", issues)
        self.assertIn("journal:3: invalid JSON entry", issues)
        self.assertNotIn("private test text", " ".join(issues))
        self.assertNotIn("source sample", " ".join(issues))


    def test_proposal_hash_is_canonical_and_available_through_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "proposal.json"
            file.write_text('{ "z": "\\u00e9", "a": [1, "text"] }')
            expected = "sha256:" + hashlib.sha256('{"a":[1,"text"],"z":"é"}'.encode()).hexdigest()
            self.assertEqual(proposal_hash({"z": "é", "a": [1, "text"]}), expected)
            process = subprocess.run(
                [sys.executable, str(ROOT / "scripts/validate_contracts.py"), "--print-proposal-hash", str(file)],
                capture_output=True, text=True, check=True,
            )
            self.assertEqual(process.stdout.strip(), expected)

    def test_approval_requires_a_proposal_and_recommendations_are_structural_only(self):
        verdict = json.loads(self.documents["verdict"].read_text())
        self.assertEqual(
            validate_contracts(self.documents["bundle"], verdict=self.documents["verdict"]).issues,
            ["verdict: approval requires a valid proposal"],
        )
        del verdict["approval"]
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "verdict.json"
            for kind in ("model", "deterministic"):
                with self.subTest(kind=kind):
                    verdict["reviewer"]["kind"] = kind
                    file.write_text(json.dumps(verdict))
                    result = validate_contracts(self.documents["bundle"], verdict=file)
                    self.assertEqual(result.issues, [])
                    self.assertEqual(result.verdict_status, "structurally_valid_only")
                    self.assertIn("verdict: claim indices and proposal_hash not checked without a valid proposal", result.unchecked)

    def test_verdict_accepts_integer_valued_numbers_for_both_indices(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "verdict.json"
            original = json.loads(self.documents["verdict"].read_text())
            for indices, issues in (
                ({"section_index": 0.0, "claim_index": 0.0}, []),
                ({"section_index": 1.0}, ["verdict: section_index and claim_index do not address a proposal claim"]),
                ({"claim_index": 3.0}, ["verdict: section_index and claim_index do not address a proposal claim"]),
            ):
                with self.subTest(indices=indices):
                    file.write_text(json.dumps(original | indices))
                    result = validate_contracts(**(self.documents | {"verdict": file}))
                    self.assertEqual(result.issues, issues)

    def test_repository_comparisons_ignore_case_and_enforce_revision(self):
        bundle = json.loads(self.documents["bundle"].read_text())
        catalog = json.loads(self.documents["catalog"].read_text())
        catalog["repository"] = catalog["repository"].upper()
        catalog["nodes"][0]["owner"]["repository"] = catalog["repository"]
        catalog["edges"][1].update(
            status="verified", evidence_refs=["endpoint"], verified_at="2026-11-25T00:00:00Z"
        )
        for source in bundle["sources"]:
            source["repository"] = source["repository"].upper()
        git_source = next(source for source in bundle["sources"] if source["kind"] == "git")
        with tempfile.TemporaryDirectory() as directory:
            bundle_file = Path(directory) / "bundle.json"
            catalog_file = Path(directory) / "catalog.json"
            catalog_file.write_text(json.dumps(catalog))
            bundle_file.write_text(json.dumps(bundle))
            self.assertEqual(validate_contracts(bundle_file, catalog=catalog_file).issues, [])
            git_source["revision"] = "a" * 40
            bundle_file.write_text(json.dumps(bundle))
            self.assertEqual(validate_contracts(bundle_file, catalog=catalog_file).issues, [
                f"bundle source {git_source['ref']}: source revision does not match bundle revision",
            ])
            git_source["revision"] = bundle["revision"]
            bundle_file.write_text(json.dumps(bundle))
            catalog["nodes"][0]["owner"]["repository"] = "different/repository"
            catalog_file.write_text(json.dumps(catalog))
            self.assertEqual(validate_contracts(bundle_file, catalog=catalog_file).issues, [
                "catalog item story-node: verified status requires evidence resolved offline at the item's repository and revision",
            ])

    def test_schema_diagnostics_hide_submitted_values_and_keys(self):
        marker = "PRIVATE TEST MARKER"
        cases = {
            "bundle": (("sources", 0), "revision", "sources.0"),
            "proposal": (("sections", 0, "claims", 0), "source_refs", "sections.0.claims.0"),
            "verdict": (("reviewer",), "kind", "reviewer"),
            "catalog": (("nodes", 0, "owner"), "repository", "nodes.0.owner"),
        }
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "contract.json"
            for kind, (location, key, label) in cases.items():
                for update in ({key: marker}, {key: {marker: marker}}, {marker: "unexpected"}):
                    with self.subTest(kind=kind, update=update):
                        value = json.loads(self.documents[kind].read_text())
                        obj = value
                        for part in location:
                            obj = obj[part]
                        obj.update(update)
                        file.write_text(json.dumps(value))
                        result = validate_contracts(**(self.documents | {kind: file}))
                        expected = "<property>" if marker in update else key
                        self.assertTrue(any(issue.startswith(f"{kind} {label}.{expected}:") for issue in result.issues))
                        self.assertNotIn(marker, " ".join(result.issues + result.unchecked))

    def test_snapshot_lookup_diagnostics_hide_unconstrained_identifier_values(self):
        fixture = json.loads(self.documents["bundle"].read_text())
        marker = "PRIVATE TEST MARKER"
        for source in fixture["sources"]:
            if source["kind"] == "storybook":
                source["story_id"] = marker
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "bundle.json"
            file.write_text(json.dumps(fixture))
            result = validate_contracts(file)
            self.assertEqual(result.issues, ["bundle source story: storybook ID absent from storybook-index.json"])
            self.assertNotIn(marker, " ".join(result.issues + result.unchecked))

    def test_proposal_lookup_diagnostics_hide_unconstrained_ref_values(self):
        fixture = json.loads(self.documents["proposal"].read_text())
        marker = "PRIVATE TEST MARKER"
        fixture["sections"][0]["claims"][0]["source_refs"] = [marker]
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "proposal.json"
            file.write_text(json.dumps(fixture))
            result = validate_contracts(self.documents["bundle"], proposal=file)
            self.assertEqual(result.issues, ["proposal sections.0.claims.0.source_refs.0: unresolved source ref"])
            self.assertNotIn(marker, " ".join(result.issues + result.unchecked))

    def test_storybook_snapshot_matches_preserved_raw_index(self):
        snapshot = json.loads((SNAPSHOTS / "storybook-index.json").read_text())
        header = snapshot["snapshot"]
        raw = (SNAPSHOTS / header["raw_locator"]).read_bytes()
        self.assertEqual("sha256:" + hashlib.sha256(raw).hexdigest(), header["content_hash"])
        projected = [
            {key: entry[key] for key in ("id", "type", "title")}
            for entry in json.loads(raw)["entries"].values()
        ]
        self.assertEqual(sorted(projected, key=lambda entry: entry["id"]), snapshot["entries"])
