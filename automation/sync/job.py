"""Configuration shared by the sync pipeline's draft and publication stages."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import partial
import os
import re
from types import MappingProxyType

from automation.sync.evidence import Evidence, read_impact, verify_manifest


def checked_payload(run_dir, root, impact, expected, doc, bundle):
    verify_manifest(read_impact(run_dir), expected)
    evidence = Evidence(run_dir, root, impact)
    return evidence.checked_payload(doc, bundle)


@dataclass(frozen=True)
class JobSpec:
    job_kind: str
    job_id_prefix: str
    prompt_names: Mapping[str, str]
    payload: Callable
    impact_decision: str
    document_decision: str
    budget_allows: Callable
    document_limit: Callable[[], int]
    batch_ref_prefix: str
    branch_format: str

    def accepts(self, doc):
        return doc["decision"] == self.document_decision

    def matches_branch(self, branch, *, flags=0):
        pattern = re.escape(self.branch_format).replace(r"\{date\}", r"\d{4}-\d{2}-\d{2}")
        return re.fullmatch(pattern, branch, flags) is not None

    def prepare_payload(self, run_dir, root, impact, expected):
        # Daily preflight already has a verified impact and shares snapshot reads.
        # DraftRun still calls payload directly, with fresh checks before every request.
        if self.payload is checked_payload:
            return Evidence(run_dir, root, impact).checked_payload
        return partial(self.payload, run_dir, root, impact, expected)


DOCS_SYNC = JobSpec(
    job_kind="doc_sync_batch",
    job_id_prefix="sync",
    prompt_names=MappingProxyType({"draft": "draft.md", "review": "review.md"}),
    payload=checked_payload,
    impact_decision="publish",
    document_decision="review",
    budget_allows=lambda budget, provider, cost, today: budget.allows(provider, cost, today),
    document_limit=lambda: min(int(os.environ.get("SYNC_MAX_DOCS_PER_RUN") or 3), 3),
    batch_ref_prefix="docs-sync/",
    branch_format="docs-sync/{date}",
)
