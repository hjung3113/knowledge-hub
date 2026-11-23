import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_docs import target_exists, validate_frontmatter, validate_page  # noqa: E402


class DocumentationChecksTests(unittest.TestCase):
    def test_frontmatter_rejects_absent_title(self):
        self.assertTrue(validate_frontmatter("---\ndescription: sample\n---\nBody"))
        self.assertFalse(validate_frontmatter("---\ntitle: Valid\n---\nBody"))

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


if __name__ == "__main__":
    unittest.main()

