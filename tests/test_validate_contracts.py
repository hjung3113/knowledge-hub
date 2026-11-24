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
    validate_atlas_sets,
    validate_contracts,
)


class ContractChecksTests(unittest.TestCase):
    def test_unresolved_view_change_hash_is_optional_but_must_be_well_formed(self):
        from validate_contracts import _validate_unresolved_view_changes

        change = {"file": "migrations/0001.sql", "line": 1, "kind": "dynamic_alter"}
        _validate_unresolved_view_changes([change])  # A snapshot written before the hash existed stays valid.
        _validate_unresolved_view_changes([dict(change, content_hash="sha256:" + "a" * 64)])
        for value in ("a" * 64, "sha256:" + "A" * 64, "sha256:" + "a" * 63, 1, None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "invalid unresolved view content hash"):
                    _validate_unresolved_view_changes([dict(change, content_hash=value)])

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
        self.assertEqual(result.unchecked, [])

    def test_negative_fixtures_fail_only_for_the_intended_reason(self):
        cases = {
            "bundle-fabricated-story.json": "storybook ID absent",
            "bundle-missing-endpoint.json": "endpoint ID absent",
            "bundle-missing-table.json": "db_table ID absent",
            "bundle-snapshot-revision.json": "snapshot revision does not match source revision",
            "bundle-fabricated-git-path.json": "git ID absent from git-tree.json",
            "bundle-git-line-past-eof.json": "line range exceeds file line count",
            "bundle-git-reversed-lines.json": "end_line precedes start_line",
            "bundle-git-hash-mismatch.json": "content_hash does not match git-tree.json",
            "bundle-missing-route.json": "route ID absent from routes.json",
            "bundle-wrong-route-method.json": "route ID absent from routes.json",
            "bundle-missing-view.json": "db_view ID absent from db-views.json",
            "bundle-git-snapshot-revision.json": "snapshot revision does not match source revision",
            "bundle-fabricated-prop.json": "component_prop ID absent from component-props.json",
            "bundle-unknown-component.json": "component_prop ID absent from component-props.json",
            "bundle-component-prop-snapshot-revision.json": "snapshot revision does not match source revision",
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
        bundle = json.loads(self.documents["bundle"].read_text())
        bundle["sources"].append({
            "ref": "adr-doc",
            "kind": "document",
            "repository": bundle["repository"],
            "revision": bundle["revision"],
            "locator": "https://example.invalid/adrs/0001",
            "classification": "public",
            "content_hash": "sha256:" + "0" * 64,
            "url": "https://example.invalid/adrs/0001",
        })
        catalog = json.loads(self.documents["catalog"].read_text())
        edge = catalog["edges"][1]
        edge.update(status="verified", verified_at="2026-11-25T00:00:00Z")
        with tempfile.TemporaryDirectory() as directory:
            bundle_path = Path(directory) / "bundle.json"
            bundle_path.write_text(json.dumps(bundle))
            path = Path(directory) / "catalog.json"
            for ref in ("missing-ref", "adr-doc", "story"):
                with self.subTest(ref=ref):
                    edge["evidence_refs"] = [ref]
                    path.write_text(json.dumps(catalog))
                    active_bundle = (
                        FIXTURES / "invalid/bundle-fabricated-story.json"
                        if ref == "story" else bundle_path
                    )
                    issues = validate_contracts(active_bundle, catalog=path).issues
                    self.assertIn(
                        "catalog item inferred-edge: verified status requires evidence resolved offline at the item's repository and revision",
                        issues,
                    )

    def test_verified_catalog_accepts_git_route_and_db_view_evidence(self):
        bundle = json.loads(self.documents["bundle"].read_text())
        rev = bundle["revision"]
        repo = bundle["repository"]
        bundle["sources"].extend([
            {
                "ref": "finding-list-route",
                "kind": "route",
                "repository": repo,
                "revision": rev,
                "locator": "apps/platform-api/src/modules/findings/routes.ts#L88-L129",
                "classification": "public",
                "content_hash": "sha256:4e67eaaa681a01a7a2a60dfc4435d945d77ab6464942eb842cbd3eb428855dda",
                "method": "GET",
                "path": "/findings",
            },
            {
                "ref": "entity-links-view",
                "kind": "db_view",
                "repository": repo,
                "revision": rev,
                "locator": "apps/platform-api/migrations/0064_canonical_read_boundary.sql#L21",
                "classification": "public",
                "content_hash": "sha256:18ef2009ac07f8e851b464f747f03768f7993caf3b92d3187b0c48a1c619b78a",
                "schema": "core",
                "view": "entity_links_app",
            },
        ])
        catalog = json.loads(self.documents["catalog"].read_text())
        catalog["nodes"].append({
            "id": "view-node",
            "kind": "db_view",
            "status": "verified",
            "evidence_refs": ["entity-links-view"],
            "revision": rev,
            "sensitivity": "public",
            "verified_at": "2026-11-25T00:00:00Z",
            "description": "Entity links read view.",
            "title": "core.entity_links_app",
            "owner": {"repository": repo},
        })
        for ref, node_from, node_to in (
            ("git-endpoints", "story-node", "endpoint-node"),
            ("git-table", "story-node", "endpoint-node"),
            ("finding-list-route", "story-node", "endpoint-node"),
            ("entity-links-view", "endpoint-node", "view-node"),
        ):
            with self.subTest(ref=ref):
                test_cat = json.loads(json.dumps(catalog))
                test_cat["edges"][1].update(
                    status="verified",
                    evidence_refs=[ref],
                    verified_at="2026-11-25T00:00:00Z",
                )
                test_cat["edges"][1]["from"] = node_from
                test_cat["edges"][1]["to"] = node_to
                with tempfile.TemporaryDirectory() as directory:
                    bpath = Path(directory) / "bundle.json"
                    cpath = Path(directory) / "catalog.json"
                    bpath.write_text(json.dumps(bundle))
                    cpath.write_text(json.dumps(test_cat))
                    result = validate_contracts(bpath, catalog=cpath)
                    self.assertEqual(result.issues, [])

                    source = next(item for item in bundle["sources"] if item["ref"] == ref)
                    fields = {
                        "git": {"locator": "locator drift from structured git path and lines"},
                        "route": {"locator": "locator drift from routes.json",
                                  "content_hash": "content_hash does not match routes.json"},
                        "db_view": {"locator": "locator drift from db-views.json",
                                    "content_hash": "content_hash does not match db-views.json"},
                    }
                    for field, reason in fields[source["kind"]].items():
                        with self.subTest(field=field):
                            value = "wrong.sql#L1" if field == "locator" else "sha256:" + "f" * 64
                            tampered = dict(bundle, sources=[
                                dict(item, **{field: value}) if item["ref"] == ref else item
                                for item in bundle["sources"]
                            ])
                            bpath.write_text(json.dumps(tampered))
                            issues = validate_contracts(bpath, catalog=cpath).issues
                            self.assertIn(f"bundle source {ref}: {reason}", issues)
                            self.assertIn(
                                "catalog item inferred-edge: verified status requires evidence resolved offline at the item's repository and revision",
                                issues,
                            )

    def test_verified_edge_rejects_invalid_git_route_view_and_missing_snapshots(self):
        invalid_cases = [
            ("bundle-fabricated-git-path.json", "git-missing"),
            ("bundle-git-line-past-eof.json", "git-past-eof"),
            ("bundle-git-reversed-lines.json", "git-reversed"),
            ("bundle-git-hash-mismatch.json", "git-endpoints"),
            ("bundle-missing-route.json", "route-missing"),
            ("bundle-wrong-route-method.json", "route-wrong-method"),
            ("bundle-missing-view.json", "view-missing"),
        ]
        catalog = json.loads(self.documents["catalog"].read_text())
        for filename, ref in invalid_cases:
            with self.subTest(filename=filename):
                test_cat = json.loads(json.dumps(catalog))
                test_cat["edges"][1].update(
                    status="verified",
                    evidence_refs=[ref],
                    verified_at="2026-11-25T00:00:00Z",
                )
                with tempfile.TemporaryDirectory() as directory:
                    cpath = Path(directory) / "catalog.json"
                    cpath.write_text(json.dumps(test_cat))
                    issues = validate_contracts(FIXTURES / "invalid" / filename, catalog=cpath).issues
                    self.assertIn(
                        "catalog item inferred-edge: verified status requires evidence resolved offline at the item's repository and revision",
                        issues,
                    )
        # Revision mismatch on git evidence also prevents verified edge
        rev_cat = json.loads(json.dumps(catalog))
        rev_cat["revision"] = "a" * 40
        rev_cat["edges"][1].update(
            status="verified",
            evidence_refs=["git-endpoints"],
            revision="a" * 40,
            verified_at="2026-11-25T00:00:00Z",
        )
        with tempfile.TemporaryDirectory() as directory:
            cpath = Path(directory) / "catalog.json"
            cpath.write_text(json.dumps(rev_cat))
            issues = validate_contracts(
                FIXTURES / "invalid/bundle-git-snapshot-revision.json",
                catalog=cpath,
            ).issues
            self.assertIn(
                "catalog item inferred-edge: verified status requires evidence resolved offline at the item's repository and revision",
                issues,
            )

        # Missing snapshot file -> cannot resolve (never resolved)
        with tempfile.TemporaryDirectory() as directory:
            empty_snaps = Path(directory) / "empty-snaps"
            empty_snaps.mkdir()
            cpath = Path(directory) / "catalog.json"
            cat = json.loads(json.dumps(catalog))
            cat["edges"][1].update(
                status="verified",
                evidence_refs=["git-endpoints"],
                verified_at="2026-11-25T00:00:00Z",
            )
            cpath.write_text(json.dumps(cat))
            issues = validate_contracts(self.documents["bundle"], snapshots=empty_snaps, catalog=cpath).issues
            self.assertIn("snapshot git-tree.json: could not load snapshot", issues)
            self.assertIn(
                "catalog item inferred-edge: verified status requires evidence resolved offline at the item's repository and revision",
                issues,
            )

    def test_git_symlink_and_binary_line_range_are_rejected(self):
        bundle = json.loads(self.documents["bundle"].read_text())
        rev = bundle["revision"]
        repo = bundle["repository"]
        with tempfile.TemporaryDirectory() as directory:
            bpath = Path(directory) / "bundle.json"
            # Symlink rejected as git blob
            symlink_bundle = dict(bundle, sources=[{
                "ref": "sym",
                "kind": "git",
                "repository": repo,
                "revision": rev,
                "locator": "CLAUDE.md",
                "classification": "public",
                "content_hash": "sha256:" + "0" * 64,
                "path": "CLAUDE.md",
            }])
            bpath.write_text(json.dumps(symlink_bundle))
            self.assertEqual(
                validate_contracts(bpath).issues,
                ["bundle source sym: git path is a symlink, not a regular file blob"],
            )
            # Binary file rejects line range
            bin_bundle = dict(bundle, sources=[{
                "ref": "bin",
                "kind": "git",
                "repository": repo,
                "revision": rev,
                "locator": "apps/platform-e2e/captures/bound.png#L1",
                "classification": "public",
                "content_hash": "sha256:" + "0" * 64,
                "path": "apps/platform-e2e/captures/bound.png",
                "start_line": 1,
            }])
            bpath.write_text(json.dumps(bin_bundle))
            self.assertEqual(
                validate_contracts(bpath).issues,
                ["bundle source bin: line range not valid for binary git file"],
            )

    def test_atlas_directory_convention_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            atlas_dir = Path(directory) / "atlas"
            count, results = validate_atlas_sets(atlas_dir)
            self.assertEqual((count, results), (0, []))

            (atlas_dir / "catalog").mkdir(parents=True)
            (atlas_dir / "bundles").mkdir(parents=True)
            snap_dir = atlas_dir / "snapshots/analytics-platform"
            snap_dir.mkdir(parents=True)
            for snap_file in SNAPSHOTS.glob("*.json"):
                (snap_dir / snap_file.name).write_bytes(snap_file.read_bytes())

            (atlas_dir / "catalog/finding.json").write_bytes(self.documents["catalog"].read_bytes())
            (atlas_dir / "bundles/finding.json").write_bytes(self.documents["bundle"].read_bytes())

            count, results = validate_atlas_sets(atlas_dir)
            self.assertEqual(count, 1)
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0][0], "finding")
            self.assertEqual(results[0][1].issues, [])

            # Missing bundle fails atlas validation
            (atlas_dir / "bundles/finding.json").unlink()
            count, results = validate_atlas_sets(atlas_dir)
            self.assertEqual(count, 1)
            self.assertEqual(results[0][1].issues, ["atlas finding: missing bundle"])

            # Standalone bundle without a catalog is still schema- and snapshot-checked
            (atlas_dir / "catalog/finding.json").unlink()
            (atlas_dir / "bundles/components-pages.json").write_bytes(self.documents["bundle"].read_bytes())
            count, results = validate_atlas_sets(atlas_dir)
            self.assertEqual(count, 1)
            self.assertEqual(results[0][0], "components-pages")
            self.assertEqual(results[0][1].issues, [])

            (atlas_dir / "bundles/components-pages.json").write_bytes(
                (FIXTURES / "invalid/bundle-fabricated-prop.json").read_bytes()
            )
            count, results = validate_atlas_sets(atlas_dir)
            self.assertEqual(count, 1)
            self.assertEqual(
                results[0][1].issues,
                ["bundle source fabricated-prop: component_prop ID absent from component-props.json"],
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
                f"bundle source {git_source['ref']}: snapshot revision does not match source revision",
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
