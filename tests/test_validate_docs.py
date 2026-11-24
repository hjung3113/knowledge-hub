import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_docs import (  # noqa: E402
    github_slug,
    target_exists,
    validate_frontmatter,
    validate_page,
    validate_repo_links,
)


class DocumentationChecksTests(unittest.TestCase):
    def test_frontmatter_rejects_absent_title(self):
        self.assertIn(
            "missing nonempty title in frontmatter",
            validate_frontmatter("---\ndescription: sample\nstatus: draft\n---\nBody"),
        )
        self.assertFalse(validate_frontmatter("---\ntitle: Valid\nstatus: draft\n---\nBody"))

    def test_doc_routes_resolve_to_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "index.mdx").write_text("---\ntitle: Home\n---\n", encoding="utf-8")
            (root / "guide").mkdir()
            (root / "guide" / "index.mdx").write_text("---\ntitle: Guide\n---\n", encoding="utf-8")
            self.assertTrue(target_exists("/docs/guide", root / "index.mdx", root))
            self.assertFalse(target_exists("/docs/missing", root / "index.mdx", root))

    def test_missing_link_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "index.mdx"
            page.write_text("---\ntitle: Home\n---\n[bad](/docs/missing)", encoding="utf-8")
            self.assertTrue(any("missing local link" in error for error in validate_page(page, root)))

    def test_frontmatter_status_and_provenance(self):
        metadata = "source_repository: owner/repo\nverified_at: 2024-02-29\n"
        cases = (
            ("", "missing status"),
            ("status: verified\n" + metadata, "verified status requires source_revision"),
            ("status: verified\n" + metadata + "source_revision: bad\n", "40-hex SHA"),
            ("status: reviewed\nverified_at: '2026-02-29'\n", "must be an ISO date"),
            ("status: draft\n" + metadata, "draft status forbids verified_at"),
            ("status: sample\n" + metadata, "sample status forbids verified_at"),
        )
        for fields, expected in cases:
            with self.subTest(fields=fields):
                issues = validate_frontmatter(f"---\ntitle: Page\n{fields}---\n")
                self.assertTrue(any(expected in issue for issue in issues), issues)
        revision = "abcdef" * 6 + "abcd"
        self.assertEqual(
            validate_frontmatter(
                f"---\ntitle: Page\nstatus: 'verified' # provenance\n{metadata}source_revision: {revision}\n---\n"
            ),
            [],
        )

    def test_mdx_accepts_plain_string_attributes_and_skips_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "page.mdx"
            body = (
                '<Card title="Fixture" href="/docs" />\n'
                '`<Unknown x={value} />`\n'
                '\n```mdx\nimport Kit from "fixture"\n{sample}\n```\n'
                '\n> ~~~mdx\n> <Unknown />\n> ~~~\n'
                '\n- sample\n  ```mdx\n  {sample}\n  ```\n'
            )
            page.write_text(f"---\ntitle: Page\nstatus: draft\n---\n{body}", encoding="utf-8")
            self.assertEqual(validate_page(page, root), [])

    def test_mdx_rejects_unsafe_syntax(self):
        cases = (
            ("<Unknown />", "not allowlisted"),
            ("<$Unknown />", "not allowlisted"),
            ("<비허용 />", "not allowlisted"),
            ("<iframe />", "not allowlisted"),
            ("<Card title={value} />", "plain string literal"),
            ("<Card title />", "plain string literal"),
            ("<Card {...props} />", "plain string literal"),
            ('<Card title="`"><Unknown /></Card>`', "not allowlisted"),
            ('<Card onClick="fixture" />', "event handler"),
            ("Text {value}", "expression braces"),
            ("<>text</>", "fragments"),
            ('import Kit from "fixture"', "unsafe/incompatible"),
            ('export{value}', "unsafe/incompatible"),
            ("<script />", "unsafe/incompatible"),
            ('<a href="java&#x09;script:fixture">Link</a>', "unsafe/incompatible"),
            ('- sample\n  ```\n{value}\n  ```', "expression braces"),
            ('`sample\n<Card />\n{value}\n`', "expression braces"),
            ('sample `text\n{value}\n`', "expression braces"),
            ('`sample\n# Heading {value}\n`', "expression braces"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            page = root / "page.mdx"
            for body, expected in cases:
                with self.subTest(body=body):
                    page.write_text(f"---\ntitle: Page\nstatus: draft\n---\n{body}", encoding="utf-8")
                    issues = validate_page(page, root)
                    self.assertTrue(any(expected in issue for issue in issues), issues)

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

