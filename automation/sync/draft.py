"""Draft and review the daily documentation batch using gated SDK calls."""

import argparse
from dataclasses import replace
from pathlib import Path
from decimal import InvalidOperation
import os
import subprocess
import sys

from automation.collectors.bundle import vc
from automation.providers import Result
from automation.providers import anthropic_client, openai_client
from automation.providers.transport import Exchange, provider_client
from automation.sync.artifacts import ATLAS, check_location, validate_impact, write_json
from automation.sync.evidence import Evidence, SourceDenied, bundles_in, canonical_json
from automation.sync.inputs import git
from automation.sync.journal import Budget, append, branch_entries, job_id, journal_entry, local_entries, now
from automation.sync.model_output import bind_review, validate_proposal, validate_review
from automation.sync.pages import document_slug

PROVIDERS = {
    "draft": ("anthropic", anthropic_client.DEFAULT_MODEL, anthropic_client.draft_proposal),
    "review": ("openai", openai_client.DEFAULT_MODEL, openai_client.review_claims),
}
REASONS = {
    "disabled", "anthropic_key_missing", "openai_key_missing", "no_publish", "source_denied",
    "source_unavailable", "input_too_large", "doc_limit", "budget_exceeded", "no_price", "already_attempted",
    "provider_error", "timeout", "validation_failed", "draft_unavailable", "draft_failed", "draft_skipped",
}
MESSAGES = {
    "disabled": "EXTERNAL_LLM_ENABLED is not true",
    "anthropic_key_missing": "ANTHROPIC_API_KEY is not set",
    "openai_key_missing": "OPENAI_API_KEY is not set",
    "no_publish": "no publishable impact",
    "source_denied": "source policy denied the input",
    "source_unavailable": "source validation failed or cited bytes are unavailable",
    "input_too_large": "input exceeds SYNC_MAX_INPUT_BYTES",
    "doc_limit": "document exceeds SYNC_MAX_DOCS_PER_RUN",
    "budget_exceeded": "budget exceeded",
    "no_price": "no price entry, budget cannot be enforced",
    "already_attempted": "job already journaled and no reusable output is available",
    "provider_error": "provider error or refusal",
    "timeout": "provider request timed out",
    "validation_failed": "model output failed validation or was incomplete",
    "draft_unavailable": "no usable model draft",
    "draft_failed": "draft job did not finish successfully",
    "draft_skipped": "draft job did not run",
}


def status(out, state, *, reason=None, documents=None):
    value = {"state": state, "documents": documents or {}}
    if reason:
        value["reason"] = reason
    write_json(out / "status.json", value)
    return value


def counted_bytes(*values):
    return sum(len(value.encode("utf-8")) for value in values)


def artifact_names(impact, doc):
    stem = f"{impact['batch_date']}-{document_slug(doc['doc_id'])}"
    return tuple(ATLAS / "proposals" / f"{stem}{suffix}.json"
                 for suffix in ("", ".review", ".receipt"))


def read_batch_result(root, impact, doc):
    ref = f"refs/remotes/origin/docs-sync/{impact['batch_date']}"
    if git(root, "show-ref", "--verify", "--quiet", ref, check=False):
        return {}, None, None
    p, r, receipt = artifact_names(impact, doc)
    def read(path):
        spec = f"{ref}:{path.as_posix()}"
        return (None if git(root, "cat-file", "-e", spec, check=False)
                else vc.parse_json(git(root, "show", spec)))
    value = read(receipt)
    if not isinstance(value, dict) or value.get("input_hash") != impact["input_hash"]:
        return {}, None, None
    return value, read(p), read(r)


def read_optional(path):
    check_location(path, allow_missing=True)
    return vc.read_json(path) if path.exists() else None


def reusable(entry, value):
    return (entry is not None and value is not None and entry["outcome"] == "succeeded"
            and entry["result_hash"] == vc.proposal_hash(value))


class DraftRun:
    def __init__(self, run_dir, root, impact, keys, client_factory):
        self.root, self.impact, self.keys = root, impact, keys
        self.out = run_dir / "draft"
        self.journal = self.out / "journal.jsonl"
        self.local = local_entries(self.journal)
        self.entries = {}
        for _, entries in branch_entries(root).values():
            self.entries.update(entries)
        for key, entry in self.local.items():
            if key in self.entries and self.entries[key] != entry:
                raise ValueError("conflicting usage journal entries")
            self.entries[key] = entry
        self.budget = Budget(root, self.entries)
        self.client_factory = client_factory
        self.system = {
            stage: (root / "apps/agent/prompts" / f"{stage}.md").read_text(encoding="utf-8")
            for stage in PROVIDERS
        }

    def keep(self, entry):
        key = entry["job_id"]
        if key not in self.local:
            append(self.journal, entry)
            self.local[key] = self.entries[key] = entry

    def run_call(self, stage, doc, payload, sensitivity, validator):
        provider, default_model, adapter = PROVIDERS[stage]
        model = os.environ.get(f"{provider.upper()}_MODEL") or default_model
        data = canonical_json(payload)
        reason = None
        if model not in self.budget.prices[provider]:
            # Model values supplied through configuration must never appear in stdout.
            model = "unpriced-model"
            reason = "no_price"
        else:
            wire = (anthropic_client.proposal_schema() if stage == "draft" else openai_client.REVIEW_SCHEMA)
            reserve = self.budget.per_attempt(provider, model, counted_bytes(self.system[stage], data,
                                                                            canonical_json(wire)))
            if not self.budget.allows(provider, reserve, now().date()):
                reason = "budget_exceeded"
        cost = 0
        if reason:
            result = Result(model, failure="budget_exceeded")
        else:
            observation = Exchange()
            with self.client_factory(provider, self.keys[stage], tuple(filter(None, self.keys.values())),
                                     observation) as client:
                result = adapter(client, model=model, system=self.system[stage], data=data)
            uncertain = max(result.uncertain_attempts, observation.uncertain_attempts)
            cost = reserve * uncertain
            try:
                for usage in result.usage:
                    cost += self.budget.cost(provider, usage)
                if result.model not in self.budget.prices[provider]:
                    raise KeyError("unpriced answering model")
            except KeyError:
                cost = max(cost, reserve * (1 + uncertain))
                result = replace(result, model="unpriced-model", value=None, failure="budget_exceeded")
                reason = "no_price"
        value = output_hash = None
        if result.value is not None:
            try:
                value = validator(result)
                serialized = canonical_json(value)
                if any(key and key in serialized for key in self.keys.values()):
                    raise ValueError("credential-like output refused")
                output_hash = vc.proposal_hash(value)
            except (ValueError, UnicodeError):
                value = None
                result = replace(result, value=None, failure="validation_failed")
        self.keep(journal_entry(self.impact, doc, provider, result, sensitivity, cost, output_hash))
        return value, reason or result.failure

    def document(self, doc, bundle, payload, sensitivity):
        target = self.out / document_slug(doc["doc_id"])
        check_location(target, allow_missing=True, directory=True)
        proposal_file = target / "proposal.json"
        verdict_file, missing_file = target / "verdicts.json", target / "missing-evidence.json"
        key, review_key = (job_id(self.impact, doc, stage) for stage in PROVIDERS)
        receipt, committed, committed_review = read_batch_result(self.root, self.impact, doc)
        entry = self.entries.get(key)
        proposal = read_optional(proposal_file)
        if not reusable(entry, proposal):
            proposal = committed
        if reusable(entry, proposal):
            validate_proposal(proposal, bundle)
            self.keep(entry)
        elif entry is not None:
            self.keep(entry)
            return {"draft": entry.get("failure_reason_code", "already_attempted"), "review": "draft_unavailable"}
        elif receipt:
            return {"draft": "already_attempted", "review": "draft_unavailable"}
        else:
            def validated(result):
                validate_proposal(result.value, bundle)
                return result.value
            proposal, reason = self.run_call("draft", doc, payload, sensitivity, validated)
            if reason:
                return {"draft": reason, "review": "draft_unavailable"}
        write_json(proposal_file, proposal)

        if not self.keys["review"]:
            return {"draft": "succeeded", "review": "openai_key_missing"}
        verdicts, missing = read_optional(verdict_file), read_optional(missing_file)
        review = {"verdicts": verdicts, "missing_evidence": missing} if verdicts is not None and missing is not None else None
        entry = self.entries.get(review_key)
        if not reusable(entry, review):
            review = committed_review
        if reusable(entry, review):
            validate_review(review["verdicts"], review["missing_evidence"], proposal, entry["model"])
            self.keep(entry)
        elif entry is not None:
            self.keep(entry)
            return {"draft": "succeeded", "review": entry.get("failure_reason_code", "already_attempted")}
        else:
            review, reason = self.run_call(
                "review", doc, dict(payload, untrusted_proposal=proposal), sensitivity,
                lambda result: bind_review(result.value, proposal, result.model),
            )
            if reason:
                return {"draft": "succeeded", "review": reason}
        write_json(verdict_file, review["verdicts"])
        write_json(missing_file, review["missing_evidence"])
        return {"draft": "succeeded", "review": "succeeded"}


def draft(run_dir, root, *, client_factory=provider_client):
    out = run_dir / "draft"
    check_location(out, allow_missing=True, directory=True)
    if os.environ.get("EXTERNAL_LLM_ENABLED") != "true":
        return status(out, "skipped", reason="disabled")
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return status(out, "skipped", reason="anthropic_key_missing")

    out.mkdir(parents=True, exist_ok=True)
    try:
        check_location(run_dir / "impact.json")
        impact = vc.read_json(run_dir / "impact.json")
        validate_impact(impact)
        if impact["decision"] != "publish":
            return status(out, "skipped", reason="no_publish")
        bundles = bundles_in(run_dir, impact)
        evidence = Evidence(run_dir, root, impact)
        keys = {"draft": key, "review": os.environ.get("OPENAI_API_KEY")}
        limit = int(os.environ.get("SYNC_MAX_DOCS_PER_RUN") or 3)
        max_bytes = int(os.environ.get("SYNC_MAX_INPUT_BYTES") or 300000)
        if limit < 0 or max_bytes < 0:
            raise ValueError("invalid draft limits")
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation, subprocess.SubprocessError):
        return status(out, "skipped", reason="source_unavailable")

    ready, denied, documents = [], [], {}
    for doc in impact["documents"]:
        bundle = bundles[doc["doc_id"]]
        try:
            sensitivity = evidence.validate_bundle(doc, bundle)
            if doc["decision"] != "review":
                continue
            payload = evidence.payload(doc, bundle)
            if counted_bytes(canonical_json(payload)) > max_bytes:
                documents[doc["doc_id"]] = {"draft": "input_too_large", "review": "draft_unavailable"}
            else:
                ready.append((doc, bundle, payload, sensitivity))
        except SourceDenied:
            if doc["decision"] == "review":
                denied.append(doc)
                documents[doc["doc_id"]] = {"draft": "source_denied", "review": "draft_unavailable"}
        except (OSError, ValueError, KeyError, TypeError):
            if doc["decision"] == "review":
                documents[doc["doc_id"]] = {"draft": "source_unavailable", "review": "draft_unavailable"}

    try:
        run = DraftRun(run_dir, root, impact, keys, client_factory)
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation, subprocess.SubprocessError):
        return status(out, "skipped", reason="source_unavailable", documents=documents)
    for doc in denied:
        job = job_id(impact, doc, "draft")
        run.keep(run.entries.get(job) or journal_entry(
            impact, doc, "anthropic", Result(PROVIDERS["draft"][1], failure="source_denied"),
            "unknown", 0, None,
        ))

    for index, (doc, bundle, payload, sensitivity) in enumerate(ready):
        if index >= limit and job_id(impact, doc, "draft") not in run.entries:
            outcome = {"draft": "doc_limit", "review": "draft_unavailable"}
        else:
            try:
                outcome = run.document(doc, bundle, payload, sensitivity)
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                outcome = {"draft": "validation_failed", "review": "draft_unavailable"}
        documents[doc["doc_id"]] = outcome
    outcomes = {result["draft"] for result in documents.values()}
    if "succeeded" not in outcomes and len(outcomes) == 1:
        return status(out, "skipped", reason=next(iter(outcomes)), documents=documents)
    return status(out, "completed", documents=documents)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--hub-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = draft(args.run_dir.absolute(), args.hub_root.resolve())
    except (OSError, ValueError, RuntimeError):
        print("draft: failed — could not write a safe draft artifact", file=sys.stderr)
        return 2
    if result["state"] == "skipped":
        print("draft: skipped — " + MESSAGES[result["reason"]])
    else:
        problems = sorted({state for doc in result["documents"].values() for state in doc.values()} - {"succeeded"})
        suffix = " — " + ", ".join(MESSAGES[item] for item in problems) if problems else ""
        print("draft: completed" + suffix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
