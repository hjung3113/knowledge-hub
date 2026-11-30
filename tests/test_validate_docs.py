import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_docs import (  # noqa: E402
    github_slug,
    MDX_ROOT,
    ROOT,
    SCHEMA,
    heading_slugs,
    extract_mdx,
    literal_attributes,
    mdx_nodes,
    validate,
    validate_repo_links,
)


class FindingEvidencePreservationTests(unittest.TestCase):
    def test_collapsed_evidence_preserves_bundled_locators(self):
        bundle = json.loads((ROOT / "atlas/bundles/finding.json").read_text())
        bundled = {}
        for source in bundle["sources"]:
            revision = source["revision"]
            if source["kind"] == "git":
                line = source.get("start_line")
                end = source.get("end_line", line)
                lines = None if line is None else f"L{line}-L{end}"
                bundled[("git", source["repository"], revision, source["path"], lines)] = source["ref"]
            elif source["kind"] == "storybook":
                observed = source.get("observed_revision", revision)
                bundled[("storybook", observed, revision, source["story_id"])] = source["ref"]

        pages = {
            "features/finding/trace.mdx": 77,
            "features/finding/flow.mdx": 34,
            "features/finding/erd.mdx": 20,
            # Overview citations are inline. Include them in bundle coverage.
            "features/finding/overview.mdx": None,
        }
        used = set()
        parsed = extract_mdx([(MDX_ROOT / page).read_text() for page in pages])
        for (page, count), document in zip(pages.items(), parsed):
            with self.subTest(page=page):
                all_nodes = list(mdx_nodes(document["tree"]))
                tags = [node for node in all_nodes if node.get("name") == "SourceRef"]
                collapsed = {id(child) for node in all_nodes if node.get("name") == "details"
                             for child in mdx_nodes(node)}
                locators = set()
                for tag in tags:
                    if count is not None:
                        self.assertIn(id(tag), collapsed)
                    attrs = literal_attributes(tag)
                    if attrs["kind"] == "git":
                        lines = attrs.get("lines")
                        if lines and "-" not in lines:
                            lines = f"{lines}-{lines}"
                        key = ("git", attrs["repo"], attrs["rev"], attrs["path"], lines)
                    elif attrs["kind"] == "storybook":
                        key = ("storybook", attrs["rev"], attrs.get("batchRev", attrs["rev"]), attrs["storyId"])
                    else:
                        continue
                    self.assertIn(key, bundled)
                    locators.add(bundled[key])
                if count is not None:
                    self.assertEqual(len(locators), count)
                used.update(locators)

        # These refs supported the catalog or LikeC4 views before #18.
        # sdk-detail-drawer-64-88 backs the catalog's verified DetailDrawer node (#92).
        elsewhere = {
            "api-compose", "api-register", "bridge-drawer", "postgres-client",
            "recovery-capture", "sdk-detail-drawer-64-88", "storybook-build", "storybook-deploy", "web-register",
        }
        self.assertEqual(used, set(bundled.values()) - elsewhere)


class SourceRefChecksTests(unittest.TestCase):
    REPO = "hjung3113/analytics-platform"
    REV = "a" * 40
    FIXTURES = ROOT / "tests/fixtures/docs/feature-evidence"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.content = self.base / "content"
        self.content.mkdir()
        atlas = self.base / "atlas"
        snapshots = atlas / "snapshots/analytics-platform"
        snapshots.mkdir(parents=True)
        policy = self.base / "automation/policy"
        policy.mkdir(parents=True)
        (policy / "sources.json").write_text(json.dumps({"repositories": {self.REPO: "public"}}))
        for filename, kind, entry in [
            ("git-tree.json", "git_tree", {"path": "real.ts", "line_count": 12}),
            ("storybook-index.json", "storybook_index", {"id": "widgets--simple"}),
        ]:
            (snapshots / filename).write_text(json.dumps({
                "snapshot": {
                    "kind": kind, "repository": self.REPO, "revision": self.REV,
                    "locator": ".", "entry_count": 2 if kind == "git_tree" else 1,
                },
                "entries": [entry, {"path": "outside.ts", "line_count": 12}] if kind == "git_tree" else [entry],
            }))
        (atlas / "bundles").mkdir()
        (atlas / "bundles/task.json").write_text(json.dumps({"repository": self.REPO, "revision": self.REV, "sources": [
            {"kind": "git", "repository": self.REPO, "revision": self.REV,
             "path": "real.ts", "start_line": 2, "end_line": 4},
            {"kind": "git", "repository": self.REPO, "revision": self.REV,
             "path": "real.ts", "start_line": 5},
            {"kind": "component_prop", "repository": self.REPO, "revision": self.REV,
             "locator": "real.ts#L7"},
            {"kind": "storybook", "repository": self.REPO, "revision": self.REV,
             "story_id": "widgets--simple"},
        ]}))

    def git_ref(self, path="real.ts", lines="L2-L4", rev=REV, repo=REPO):
        return f'<SourceRef kind="git" repo="{repo}" rev="{rev}"\n path="{path}" lines="{lines}" />'

    def story_ref(self, story="widgets--simple", rev=REV):
        return f"<SourceRef kind='storybook' storyId='{story}' rev='{rev}' />"

    def check(self, body, page="index.mdx", revision=None, bundle=None):
        header = f"source_repository: {self.REPO}\nsource_revision: {revision}\n" if revision else ""
        if bundle is not None:
            header += f"feature_bundle: {bundle}\n"
        return self.check_page(f"---\n{header}---\n\n{body}\n" if header else body, page)

    def check_page(self, text, page):
        page_path = self.content / page
        page_path.parent.mkdir(parents=True, exist_ok=True)
        page_path.write_text(text, encoding="utf-8")
        try:
            return validate(self.content, SCHEMA, evidence_root=self.base)
        finally:
            page_path.unlink()

    def test_resolves_multiline_git_and_storybook_refs_with_bundle_membership(self):
        self.assertEqual(self.check(
            "\n\n".join((self.git_ref(), self.git_ref(lines="L5"), self.git_ref(lines="L7"), self.story_ref())),
            page="features/task/nested/index.mdx", revision=self.REV, bundle="task",
        ), [])

    def test_rejects_contained_git_range_without_an_exact_bundle_source(self):
        for lines in ("L3-L4", "L3"):
            with self.subTest(lines=lines):
                issues = self.check(self.git_ref(lines=lines), revision=self.REV, bundle="task")
                self.assertEqual(len(issues), 1)
                self.assertIn(f"real.ts#{lines}", issues[0])

    def test_rejects_unresolvable_git_or_storybook_locators(self):
        for body, expected in [
            (self.git_ref(path="made-up.ts"), "not a regular blob"),
            (self.git_ref(lines="L2-L13"), "outside the git blob"),
            (self.git_ref(repo="another/analytics-platform"), "not allowlisted"),
            (self.story_ref(story="widgets--missing"), "Story ID is missing"),
        ]:
            with self.subTest(body=body):
                issues = self.check(body, revision=self.REV, bundle="task")
                self.assertEqual(len(issues), 1)
                self.assertIn(expected, issues[0])

    def test_rejects_stale_snapshot_revisions(self):
        snapshots = self.base / "atlas/snapshots/analytics-platform"
        for filename, body, expected in (
            ("git-tree.json", self.git_ref(), "does not match the snapshot"),
            ("storybook-index.json", self.story_ref(), "does not match the snapshot's observed revision"),
        ):
            with self.subTest(filename=filename):
                path = snapshots / filename
                data = json.loads(path.read_text())
                data["snapshot"]["revision"] = "b" * 40
                path.write_text(json.dumps(data))
                issues = self.check(body, revision=self.REV, bundle="task")
                self.assertEqual(len(issues), 1)
                self.assertIn(expected, issues[0])

    def test_rejects_page_revision_mismatch(self):
        issues = self.check(self.git_ref(rev="b" * 40), revision=self.REV, bundle="task")
        self.assertEqual(len(issues), 1)
        self.assertIn("differs from page source_revision", issues[0])

    def test_rejects_feature_bundle_fixture_violations(self):
        for name, page, expected in [
            ("unbundled-path", "features/task/nested/page.mdx", "outside.ts#L2-L4"),
            ("outside-excerpt", "flows/task.mdx", "real.ts#L2-L5"),
            ("revision-mismatch", "data-apis/task-erd.mdx", "source_revision differs from feature bundle revision"),
            ("missing-bundle", "flows/task.mdx", "missing feature bundle"),
        ]:
            with self.subTest(fixture=name):
                issues = self.check_page((self.FIXTURES / f"{name}.mdx").read_text(), page)
                self.assertEqual(len(issues), 1)
                self.assertIn(expected, issues[0])

    def test_applies_declared_bundle_to_flow_erd_and_atlas_pages(self):
        for page in ("flows/task.mdx", "data-apis/task-erd.mdx", "system-atlas/task.mdx"):
            with self.subTest(page=page):
                self.assertEqual(self.check(self.git_ref(), page=page, revision=self.REV, bundle="task"), [])

    def test_checks_declared_feature_directory_bundle_even_without_refs(self):
        self.assertIn("missing feature bundle: survey", self.check("", page="features/survey/index.mdx", bundle="survey")[0])
        self.assertIn("must match its feature route",
                      self.check("", page="features/survey/index.mdx", revision=self.REV, bundle="task")[0])
        self.assertIn("source_revision differs from feature bundle revision",
                      self.check("", page="features/task/index.mdx", bundle="task")[0])

    def test_whole_file_reference_requires_whole_file_evidence(self):
        ref = self.git_ref().replace(' lines="L2-L4"', "")
        issues = self.check(ref, page="features/task/index.mdx", revision=self.REV, bundle="task")
        self.assertEqual(len(issues), 1)
        self.assertIn("real.ts (whole file)", issues[0])

        bundle_path = self.base / "atlas/bundles/task.json"
        bundle = json.loads(bundle_path.read_text())
        bundle["sources"] = [{"kind": "git", "repository": self.REPO, "revision": self.REV, "path": "real.ts"}]
        bundle_path.write_text(json.dumps(bundle))

        self.assertEqual(self.check(ref, revision=self.REV, bundle="task"), [])
        issues = self.check(self.git_ref(), revision=self.REV, bundle="task")
        self.assertEqual(len(issues), 1)
        self.assertIn("real.ts#L2-L4", issues[0])

    def test_ignores_code_examples_and_document_refs(self):
        example = self.git_ref(path="example.ts").replace("\n", " ")
        self.assertEqual(self.check(
            "`" + example + "`\n\n```mdx\n" + example + "\n```\n\n"
            '<SourceRef kind="document" url="https://github.com/example/project/issues/1" />'
        ), [])


class DocumentationChecksTests(unittest.TestCase):
    def test_content_file_set_and_navigation_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.mdx").touch()
            (root / "stray.md").touch()
            (root / "meta.ts").touch()
            (root / "meta.json").write_text('{"title": NaN}', encoding="utf-8")
            issues = validate(root, SCHEMA)
            self.assertEqual(len(issues), 3)
            self.assertTrue(any(issue.startswith("stray.md: unsupported content file") for issue in issues))
            self.assertTrue(any(issue.startswith("meta.ts: unsupported content file") for issue in issues))
            self.assertTrue(any(issue.startswith("meta.json: invalid navigation JSON") for issue in issues))

    def test_symlinked_content_root_or_ancestor_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / "real"
            (real / "docs").mkdir(parents=True)
            (real / "docs" / "index.mdx").touch()
            self.assertEqual(validate(real / "docs", SCHEMA, anchor=base), [])
            (base / "linked-root").symlink_to(real / "docs", target_is_directory=True)
            issues = validate(base / "linked-root", SCHEMA, anchor=base)
            self.assertTrue(issues and "must be a real directory" in issues[0], issues)
            (base / "linked-parent").symlink_to(real, target_is_directory=True)
            issues = validate(base / "linked-parent" / "docs", SCHEMA, anchor=base)
            self.assertTrue(issues and "linked-parent" in issues[0], issues)

    def test_hidden_entries_are_skipped_like_the_collection_globs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.mdx").touch()
            (root / ".hidden.mdx").touch()
            (root / ".drafts").mkdir()
            (root / ".drafts" / "page.mdx").touch()
            (root / ".DS_Store").touch()
            self.assertEqual(validate(root, SCHEMA), [])

    def test_repository_markdown_uses_commonmark_line_endings(self):
        for separator in ("\u2028", "\u2029", "\u0085", "\v", "\f"):
            with self.subTest(separator=repr(separator)), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                page = root / "README.md"
                source = f"Example{separator}```\r\n# Visible\r[bad](missing.md)\n"
                page.write_bytes(source.encode("utf-8"))
                self.assertIn("visible", heading_slugs(source))
                self.assertEqual(validate_repo_links(root), [
                    "README.md: missing relative link target: missing.md",
                ])

    def test_github_slug_keeps_korean_and_discards_punctuation(self):
        self.assertEqual(github_slug("한글 제목 & API 테스트!"), "한글-제목--api-테스트")
        self.assertEqual(github_slug("Café —  A_B · ℹ️"), "café---a_b--ℹ️")

    def test_repo_markdown_treats_fumadocs_id_marker_as_heading_text(self):
        self.assertEqual(heading_slugs("## Sample [#MixedCase]"), {"sample-mixedcase"})

    def test_repo_links_check_relative_files_directories_and_anchors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            docs = root / "docs"
            docs.mkdir()
            (docs / "Korean Guide.md").write_text(
                "# 한글 제목!\n\n## 한글 제목!\n\nSetup\n-----\n\n```\n# Fenced\n```",
                encoding="utf-8",
            )
            (root / "README.md").write_text(
                "[directory](docs/)\n"
                "[head](<docs/Korean Guide.md#한글-제목>)\n"
                "[duplicate](docs/Korean%20Guide.md#한글-제목-1)\n"
                "[setext][target]\n"
                "[target]: <docs/Korean Guide.md#setup>\n"
                "[[nested label]](docs/nested(foo(bar)).md)\n"
                "[missing file](docs/missing.md#setup)\n"
                "[fenced anchor](<docs/Korean Guide.md#fenced>)\n"
                "[remote](https://example.invalid/missing.md)\n"
                "`[inline example](missing.md)`\n"
                "~~~\n[fenced example](missing.md)\n~~~\n",
                encoding="utf-8",
            )
            self.assertEqual(validate_repo_links(root), [
                "README.md: missing relative link target: docs/nested(foo(bar)).md",
                "README.md: missing relative link target: docs/missing.md#setup",
                "README.md: missing Markdown heading anchor: docs/Korean Guide.md#fenced",
            ])


    def test_home_doc_map_introduces_the_verified_platform_atlas(self):
        docs = Path(__file__).resolve().parents[1] / "apps/docs/content/docs"
        entry = [
            line for line in (docs / "getting-started/index.mdx").read_text(encoding="utf-8").splitlines()
            if line.startswith("- [전체 지도](/docs/getting-started/map/)")
        ]
        self.assertEqual(len(entry), 1)
        # The map line names the real atlas; the fictional LikeC4 sample is introduced on the section page.
        self.assertIn("검증된 Analytics Platform 아틀라스", entry[0])
        self.assertNotIn("샘플", entry[0])
        section = (docs / "getting-started/index.mdx").read_text(encoding="utf-8")
        self.assertIn("(/docs/getting-started/map/", section)
        self.assertIn("[LikeC4 샘플](/docs/atlas-samples/likec4)", section)


if __name__ == "__main__":
    unittest.main()

