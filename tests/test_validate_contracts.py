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
        self.assertEqual(result.unchecked, [
            "bundle source git-endpoints (git): locator not checked offline",
            "bundle source git-table (git): locator not checked offline",
        ])

    def test_negative_fixtures_fail_only_for_the_intended_reason(self):
        cases = {
            "bundle-fabricated-story.json": "storybook ID fabricated--story absent",
            "bundle-missing-endpoint.json": "endpoint ID fixture.missing absent",
            "bundle-missing-table.json": "db_table ID core.fixture_missing absent",
            "bundle-snapshot-revision.json": "snapshot revision does not match source revision",
            "proposal-unresolved-ref.json": "proposal section 0 claim 0: unresolved source ref missing-ref",
            "proposal-revision.json": "proposal: source_revision does not match bundle revision",
            "proposal-provider-usage.json": "'provider_usage' was unexpected",
            "catalog-unresolved-ref.json": "catalog item inferred-edge: unresolved source ref missing-ref",
            "catalog-no-evidence.json": "catalog edges.1.evidence_refs: [] should be non-empty",
            "catalog-null-verified-at.json": "catalog edges.1.verified_at: None is not of type 'string'",
            "catalog-missing-node.json": "catalog item inferred-edge: missing to node missing-node",
            "catalog-duplicate-id.json": "catalog item story-node: duplicate catalog ID",
            "verdict-model-approval.json": "verdict reviewer.kind: 'human' was expected",
            "journal-raw-text.jsonl": "journal:1 <root>: schema violation (additionalProperties)",
        }
        for filename, message in cases.items():
            with self.subTest(filename=filename):
                kind = filename.split("-", 1)[0]
                documents = {"bundle": self.documents["bundle"]}
                if kind == "verdict":
                    documents["proposal"] = self.documents["proposal"]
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
        self.assertIn("db_table ID core.fixture_missing absent", process.stderr)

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
                        "catalog item inferred-edge: verified status requires evidence resolved offline",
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
                    self.assertTrue(any("is not a 'date-time'" in issue for issue in result.issues))

    def test_journal_checks_every_line_without_echoing_values(self):
        valid = self.documents["journal"].read_text()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "journal.jsonl"
            path.write_text(valid + '{"private test text": "source sample"}\n' + "invalid text\n" + valid)
            issues = validate_contracts(self.documents["bundle"], journal=path).issues
        self.assertIn("journal:2 <root>: schema violation (additionalProperties)", issues)
        self.assertIn("journal:3: invalid JSON entry", issues)
        self.assertNotIn("private test text", " ".join(issues))
        self.assertNotIn("source sample", " ".join(issues))
