"""Exact PR #26 review probes against the pinned atlas snapshots."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_docs import ROOT, read_json, validate  # noqa: E402


class Review22Regressions(unittest.TestCase):
    REPO = "hjung3113/analytics-platform"
    REV = read_json(ROOT / "atlas/bundles/finding.json")["revision"]
    PROBE = "features/finding/probe.mdx"
    OUTSIDE = (
        f'<SourceRef kind="git" repo="{REPO}" rev="{REV}" path="README.md" lines="L1" />'
    )
    INSIDE = (
        f'<SourceRef kind="git" repo="{REPO}" rev="{REV}" '
        'path="platform/findings/src/index.ts" lines="L24-L41" />'
    )
    BLOB = f"https://github.com/{REPO}/blob/{REV}/README.md#L1"

    def check(self, body, page=PROBE, *, bundle="finding", repository=REPO, status="verified",
              evidence_root=ROOT):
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
            return "\n".join(validate(root, evidence_root=evidence_root))

    def test_bundle_declaration_cannot_be_removed(self):
        for page in ("features/finding/flow.mdx", "features/finding/erd.mdx",
                     "getting-started/map.mdx", "features/finding/components.mdx",
                     "server-data/database/db-reference.mdx", "features/task.mdx", self.PROBE):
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
        page = "features/index.mdx"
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
                     '<SourceRef kind="storybook"', 'batchRev=', '`server-data/database/`'):
            with self.subTest(text=text):
                self.assertIn(text, guide)

    def test_evidence_requires_a_bundle_after_a_route_move(self):
        badge = '<EvidenceStatus status="verified" />'
        for page in ("index.mdx", "developer-guide/probe.mdx", "platform-foundation/probe.mdx",
                     "server-data/probe.mdx", "menus/probe.mdx", "guides/probe.mdx",
                     "getting-started/probe.mdx"):
            with self.subTest(page=page):
                self.assertIn("requires feature_bundle", self.check(
                    f"- Claim {badge} {self.OUTSIDE}", page, bundle=None,
                ))
                self.assertIn("missing from the feature bundle", self.check(
                    f"- Claim {badge} {self.OUTSIDE}", page,
                ))
                self.assertIn("requires feature_bundle", self.check(
                    self.INSIDE, page, bundle=None, status="draft",
                ))
                self.assertEqual(self.check(f"- Claim {badge} {self.INSIDE}", page), "")

    def test_generated_and_verified_content_triggers_binding_on_draft_pages(self):
        badge = '<EvidenceStatus status="verified" />'
        for body in (
            badge, '<PropsTable component="Callout" />', '<StoryList title="표시/Callout" />',
            f'<SourceRef kind="document" status="verified" url="{self.BLOB}" />',
            f'<SourceRef kind="storybook" storyId="셸·패널-셸--list" rev="{self.REV}" />',
        ):
            with self.subTest(body=body):
                self.assertIn("requires feature_bundle", self.check(
                    body, "guides/probe.mdx", bundle=None, status="draft",
                ))

    def test_discarded_children_cannot_support_a_verified_badge(self):
        self.assertIn("EvidenceStatus cannot have children", self.check(
            f'- Claim <EvidenceStatus status="verified">{self.INSIDE}</EvidenceStatus>',
        ))
        wrapper = '<SourceRef kind="document" url="https://github.com/hjung3113/knowledge-hub/issues/22">'
        self.assertIn("requires bundle-checked evidence in the same claim", self.check(
            f'- Claim <EvidenceStatus status="verified" /> {wrapper}{self.INSIDE}</SourceRef>',
        ))

    def test_heading_claim_cannot_borrow_evidence_from_its_list_item(self):
        heading = '- ## Claim <EvidenceStatus status="verified" />'
        self.assertIn("requires bundle-checked evidence in the same claim", self.check(
            f"{heading}\n\n  {self.INSIDE}",
        ))
        self.assertEqual(self.check(f"{heading} {self.INSIDE}"), "")

    def test_refs_inside_tabs_or_hidden_elements_cannot_support_verified_badges(self):
        claim = '- Unsupported policy <EvidenceStatus status="verified" />'
        tabs = (
            '\n\n  <CodeBlockTabs value="shown">\n'
            '  <CodeBlockTab value="shown">Visible example</CodeBlockTab>\n'
            f'  <CodeBlockTab value="unused">{self.INSIDE}</CodeBlockTab>\n'
            '  </CodeBlockTabs>'
        )
        for wrapped_ref in (
            tabs,
            f'\n\n  <Cards hidden="hidden">{self.INSIDE}</Cards>',
            f'\n\n  <Cards hidden>{self.INSIDE}</Cards>',
            f'\n\n  <Cards aria-hidden="false">{self.INSIDE}</Cards>',
            f'\n\n  <CodeBlockTab>{self.INSIDE}</CodeBlockTab>',
            f'\n\n  <Tabs>{self.INSIDE}</Tabs>',
            f'\n\n  <Tab>{self.INSIDE}</Tab>',
        ):
            with self.subTest(wrapped_ref=wrapped_ref):
                self.assertIn("requires bundle-checked evidence in the same claim", self.check(
                    claim + wrapped_ref, status="draft",
                ))
        self.assertEqual(self.check(f"{claim} {self.INSIDE}", status="draft"), "")

    def test_historical_sync_log_requires_visible_citation_in_the_same_claim(self):
        page = "decisions-operations/sync-log/old.mdx"
        badge = '<EvidenceStatus status="verified" />'
        claim = f"- Historical claim {badge}"
        ref = self.INSIDE.replace("platform/findings/src/index.ts", "historical/removed.ts")
        for body in (badge, claim, f"{claim}\n- Another claim {ref}"):
            with self.subTest(body=body):
                self.assertIn("requires a visible citation in the same claim", self.check(
                    body, page, bundle=None, status="draft",
                ))
        self.assertEqual(self.check(f"{claim} {ref}", page, bundle=None, status="draft"), "")

    def test_authored_revision_cannot_override_frontmatter(self):
        revision = (
            '<Revision status="verified" source_repository="other/analytics-platform" '
            f'source_revision="{self.REV}" verified_at="2026-11-25" />'
        )
        self.assertIn("authored Revision", self.check(revision))
        self.assertIn("authored Revision", self.check(
            revision, "features/index.mdx", bundle=None, status="draft",
        ))

    def test_verified_likec4_node_links_must_resolve_in_the_rendering_pages_bundle(self):
        view = '<LikeC4 model="platform" viewId="finding_frontend" label="Finding" />'
        page = "server-data/probe.mdx"
        self.assertEqual(self.check(view, page), "")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "atlas", root / "atlas")
            shutil.copytree(ROOT / "automation/policy", root / "automation/policy")
            model = root / "atlas/models/platform/platform.c4"
            source = model.read_text(encoding="utf-8")
            start = source.index("catalogId 'finding_screen_route'")
            link = f"https://github.com/{self.REPO}/blob/{self.REV}/platform/findings/src/index.ts#L24-L41"
            model.write_text(source[:start] + source[start:].replace(link, self.BLOB, 1), encoding="utf-8")
            issues = self.check(view, page, evidence_root=root)
            self.assertIn("finding_screen_route", issues)
            self.assertIn("missing from the feature bundle: README.md", issues)
        self.assertIn("requires feature_bundle", self.check(view, page, bundle=None, status="draft"))
        self.assertIn("missing from the feature bundle", self.check(view, page, bundle="components-pages"))

    def test_platform_storybook_deep_links_require_typed_refs_in_verified_claims(self):
        badge = '<EvidenceStatus status="verified" />'
        story = "https://hjung3113.github.io/analytics-platform/storybook/?path=/story/표시-callout--compact"
        claim = f"- Claim {badge} {self.INSIDE}"
        self.assertIn("requires a storybook SourceRef", self.check(f"{claim} [Story]({story})"))
        self.assertIn("requires a storybook SourceRef", self.check(
            f"{claim} [Story][ref]\n\n[ref]: {story.replace('/story/', '%2Fdocs%2F')}",
        ))
        self.assertEqual(self.check(f"[Story]({story})\n\n{claim}"), "")
        self.assertEqual(self.check(f"[Story]({story})", "guides/probe.mdx", bundle=None, status="draft"), "")

    def test_jsx_platform_link_attributes_are_case_insensitive(self):
        badge = '<EvidenceStatus status="verified" />'
        story = "https://hjung3113.github.io/analytics-platform/storybook/?path=/story/표시-callout--compact"
        claim = f"- Claim {badge} {self.INSIDE}"
        for attribute in ("HREF", "Href"):
            with self.subTest(attribute=attribute):
                self.assertIn("requires a storybook SourceRef", self.check(
                    f'{claim} <a {attribute}="{story}">Story</a>',
                ))
                self.assertIn("requires a git SourceRef", self.check(
                    f'{claim} <Card {attribute}="{self.BLOB}" title="Source" />',
                ))
