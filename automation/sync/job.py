"""Configuration shared by the sync pipeline's draft and publication stages."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
import os
import re
from types import MappingProxyType

from automation.sync.evidence import Evidence


@dataclass(frozen=True)
class JobSpec:
    job_kind: str
    job_id_prefix: str
    prompt_names: Mapping[str, str]
    payload: Callable[[Evidence, dict, dict], dict]
    impact_decision: str
    document_decision: str
    budget_allows: Callable
    document_limit: Callable[[], int]
    batch_ref_prefix: str
    branch_format: str
    run_usd_cap: Callable[[], Decimal] | None = None
    enablement: Callable[[str], bool] | None = None
    recheck_send_budget: bool = False
    open_branches_env: str | None = None

    def enabled(self, operation):
        return self is DOCS_SYNC or (self.enablement is not None and self.enablement(operation))

    @property
    def result_namespace(self):
        return "" if self.job_id_prefix == "sync" else self.job_id_prefix

    @property
    def draft_directory(self):
        return f"{self.result_namespace}-draft" if self.result_namespace else "draft"

    def accepts(self, doc):
        return doc["decision"] == self.document_decision

    def matches_branch(self, branch, *, flags=0):
        pattern = re.escape(self.branch_format).replace(r"\{date\}", r"\d{4}-\d{2}-\d{2}")
        return re.fullmatch(pattern, branch, flags) is not None


DOCS_SYNC = JobSpec(
    job_kind="doc_sync_batch",
    job_id_prefix="sync",
    prompt_names=MappingProxyType({"draft": "draft.md", "review": "review.md"}),
    payload=Evidence.payload,
    impact_decision="publish",
    document_decision="review",
    budget_allows=lambda budget, provider, cost, today: budget.allows(provider, cost, today),
    document_limit=lambda: min(int(os.environ.get("SYNC_MAX_DOCS_PER_RUN") or 3), 3),
    batch_ref_prefix="docs-sync/",
    branch_format="docs-sync/{date}",
    open_branches_env="DOCS_SYNC_OPEN_BRANCHES_FILE",
)
