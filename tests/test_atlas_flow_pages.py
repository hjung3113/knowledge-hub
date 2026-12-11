import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import atlas_flow_pages  # noqa: E402


class AtlasFlowPagesTests(unittest.TestCase):
    def test_committed_pages_match_their_source_flows(self):
        # Fails when a flow.mdx (or the generator) changed without regenerating its page.
        self.assertEqual(atlas_flow_pages.main(["--check"]), 0)

    def test_check_reports_a_page_that_drifted(self):
        real = atlas_flow_pages.page
        with mock.patch.object(atlas_flow_pages, "page", lambda feature: real(feature) + "\n"):
            self.assertEqual(atlas_flow_pages.main(["--check", "task"]), 1)

    def test_unknown_mermaid_line_is_an_error(self):
        with self.assertRaisesRegex(SystemExit, "unparsed mermaid line"):
            atlas_flow_pages.parse_mermaid(["sequenceDiagram\nparticipant A as a\nA-xA: 1. lost"], {})

    def test_unnumbered_note_belongs_to_the_step_before_it(self):
        _, sequence = atlas_flow_pages.parse_mermaid(
            ["participant A as a\nA->>A: 1. one\nNote over A: after one\nA->>A: 2. two"], {})
        self.assertEqual([item["step"] for item in sequence], [1, 1, 2])

    def test_step_without_evidence_badge_is_not_marked_unknown(self):
        _, data, _ = atlas_flow_pages.build("survey")
        self.assertEqual({step["evidence"] for step in data["steps"]}, {atlas_flow_pages.NO_STATUS})


if __name__ == "__main__":
    unittest.main()
