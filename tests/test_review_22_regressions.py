"""Exact PR #26 review probes against the pinned atlas snapshots."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_docs import ROOT, validate  # noqa: E402


class Review22Regressions(unittest.TestCase):
    REPO = "hjung3113/analytics-platform"
    REV = "5f443aeff4ab5bba800ba19374b51366f81b370d"
    PROBE = "features/finding/probe.mdx"
    OUTSIDE = (
        f'<SourceRef kind="git" repo="{REPO}" rev="{REV}" path="README.md" lines="L1" />'
    )
    INSIDE = (
        f'<SourceRef kind="git" repo="{REPO}" rev="{REV}" '
        'path="platform/findings/src/index.ts" lines="L24" />'
    )
    BLOB = f"https://github.com/{REPO}/blob/{REV}/README.md#L1"

    def check(self, body, page=PROBE, *, bundle="finding", repository=REPO, status="verified"):
        header = (f"---\ntitle: Review probe\nstatus: {status}\nsource_repository: {repository}\n"
                  f"source_revision: {self.REV}\n")
        if status == "verified":
            header += "verified_at: '2026-11-25'\n"
        if bundle:
            header += f"feature_bundle: {bundle}\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / page
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(header + "---\n\n" + body + "\n", encoding="utf-8")
            return "\n".join(validate(root))

    def test_bundle_declaration_cannot_be_removed(self):
        for page in ("flows/finding-status-change.mdx", "data-apis/finding-erd.mdx",
                     "system-atlas/platform.mdx", "data-apis/db-reference.mdx",
                     "database/db-reference.mdx", "features/task.mdx", self.PROBE):
            with self.subTest(page=page):
                self.assertIn("requires feature_bundle", self.check(self.OUTSIDE, page, bundle=None))

    def test_multiline_attribute_does_not_hide_live_git_ref(self):
        document = (
            '<SourceRef kind="document" url="https://github.com/hjung3113/knowledge-hub/issues/22" '
            'label="Issue\n```\ntext" />'
        )
        self.assertIn("missing from the feature bundle", self.check(f"{document}\n\n{self.OUTSIDE}"))

    def test_document_ref_cannot_cite_platform_blob_as_verified(self):
        self.assertIn("requires a git SourceRef", self.check(
            f'<SourceRef kind="document" status="verified" url="{self.BLOB}" />'
        ))

    def test_document_ref_cannot_display_verified_navigation(self):
        self.assertIn("document SourceRef cannot be verified", self.check(
            '<SourceRef kind="document" status="verified" url="https://github.com/hjung3113/knowledge-hub/issues/22" />'
        ))

    def test_markdown_platform_blob_cannot_support_verified_badge(self):
        badge = '<EvidenceStatus status="verified" />'
        self.assertIn("requires a git SourceRef", self.check(f"[source]({self.BLOB}) {badge}"))

    def test_props_table_requires_bundled_locators(self):
        issues = self.check('<PropsTable component="Callout" />')
        self.assertIn("Callout.tsx", issues)
        self.assertIn("missing from the feature bundle", issues)

    def test_story_list_requires_bundled_locators(self):
        issues = self.check('<StoryList title="표시/Callout" />')
        self.assertIn("표시-callout--compact", issues)
        self.assertIn("missing from the feature bundle", issues)

    def test_verified_list_item_requires_live_evidence_in_same_claim(self):
        claim = '- Finding records are retained forever. <EvidenceStatus status="verified" />'
        for body in (claim, f"{claim}\n\n  ```mdx\n  {self.INSIDE}\n  ```",
                     f"{claim}\n- A neighboring claim. {self.INSIDE}"):
            with self.subTest(body=body):
                self.assertIn("requires bundle-checked evidence in the same claim", self.check(body))

    def test_claim_containers_accept_live_refs_without_sharing_them(self):
        badge = '<EvidenceStatus status="verified" />'
        valid = (
            f"- Finding route. {badge} {self.INSIDE}\n\n"
            f"| Claim | Evidence |\n| --- | --- |\n| Finding route {badge} | {self.INSIDE} |\n\n"
            f"<details>\n<summary>Finding route {badge}</summary>\n\n{self.INSIDE}\n\n</details>\n\n"
            f'<TraceLayer layer="frontend" /> Finding route {badge} {self.INSIDE}'
        )
        self.assertEqual(self.check(valid, "features/finding.mdx"), "")
        invalid = f"- Parent claim {badge}\n  - Nested evidence {self.INSIDE}"
        self.assertIn("requires bundle-checked evidence in the same claim", self.check(invalid))

    def test_links_cannot_join_a_verified_claim_through_references_or_url_variants(self):
        badge = '<EvidenceStatus status="verified" />'
        url = self.BLOB.replace("/blob/", "/%62lob/").replace("https://", "//")
        body = f"- Verified claim {badge} {self.INSIDE} [source][ref]\n\n[ref]: {url}"
        self.assertIn("requires a git SourceRef", self.check(body))
        self.assertEqual(self.check(f"[navigation]({self.BLOB})\n\n- Claim {badge} {self.INSIDE}"), "")

    def test_navigation_exception_is_limited_to_pages_without_evidence(self):
        page = "flows/index.mdx"
        self.assertIn("requires feature_bundle", self.check(self.INSIDE, page, bundle=None, status="draft"))
        self.assertEqual(self.check("[Hub](https://github.com/hjung3113/knowledge-hub)",
                                    page, bundle=None, status="draft"), "")

    def test_page_repository_must_match_bundle(self):
        self.assertIn("source_repository differs from feature bundle repository",
                      self.check(self.INSIDE, repository="other/analytics-platform"))

    def test_writer_example_has_complete_copyable_inputs(self):
        guide = (ROOT / "atlas/README.md").read_text(encoding="utf-8")
        for text in ("pip install -r requirements-dev.txt", '"bundle_id":', "--collected-at",
                     "meta.json", "source_repository:", "feature_bundle:",
                     '<EvidenceStatus status="verified" />', '<SourceRef kind="git"',
                     '<SourceRef kind="storybook"', 'batchRev=', '`database/`'):
            with self.subTest(text=text):
                self.assertIn(text, guide)
