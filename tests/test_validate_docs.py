import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_docs import (  # noqa: E402
    github_slug,
    SCHEMA,
    heading_slugs,
    validate,
    validate_repo_links,
)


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


if __name__ == "__main__":
    unittest.main()

