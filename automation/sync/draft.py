"""Draft and review the daily documentation batch using gated SDK calls."""

import argparse
from dataclasses import replace
from pathlib import Path
from decimal import Decimal, InvalidOperation
import os
import re
import subprocess
import sys
import tempfile

from automation.collectors.bundle import vc
from automation.providers import Result
from automation.providers import anthropic_client, openai_client
from automation.providers.transport import Exchange, provider_client
from automation.sync.artifacts import ATLAS, check_location, write_json
from automation.sync.evidence import (
    Evidence, InputTooLarge, SourceDenied, bundles_in, canonical_json, fresh_evidence, manifest_digest, read_impact,
    verify_manifest,
)
from automation.sync.inputs import git
from automation.sync.job import DOCS_SYNC
from automation.sync.journal import (
    Budget, amount, cycle_start, find_entry, job_id, journal_entry, journal_history, local_entries, now,
    read_ref_json, remote_journal_tip, reservation_owner, result_path, run_reserved_usd, settles, usage_cost,
    usage_date, write_entry,
)
from automation.sync.model_output import bind_review, validate_proposal, validate_review
from automation.sync.pages import document_slug

PROVIDERS = {
    "draft": ("anthropic", anthropic_client.DEFAULT_MODEL, anthropic_client.draft_proposal),
    "review": ("openai", openai_client.DEFAULT_MODEL, openai_client.review_claims),
}
MAX_PROPOSAL_BYTES = 128_000
REASONS = {
    "disabled", "anthropic_key_missing", "openai_key_missing", "no_publish", "source_denied",
    "source_unavailable", "input_too_large", "doc_limit", "budget_exceeded", "no_price", "already_attempted",
    "provider_error", "timeout", "validation_failed", "draft_unavailable", "draft_failed", "draft_skipped",
    "reservation_unconfirmed",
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
    "reservation_unconfirmed": "remote usage reservation could not be confirmed",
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


def limits(*, spec=DOCS_SYNC):
    limit = spec.document_limit()
    max_bytes = int(os.environ.get("SYNC_MAX_INPUT_BYTES") or 300000)
    if limit < 0 or max_bytes < 0:
        raise ValueError("invalid draft limits")
    return limit, max_bytes


def call_estimate(root, budget, stage, data, *, review_upper_bound=False, spec=DOCS_SYNC):
    return call_estimate_bytes(root, budget, stage, counted_bytes(data),
                               review_upper_bound=review_upper_bound, spec=spec)


def call_estimate_bytes(root, budget, stage, data_bytes, *, review_upper_bound=False, spec=DOCS_SYNC):
    provider, default_model, _ = PROVIDERS[stage]
    model = os.environ.get(f"{provider.upper()}_MODEL") or default_model
    system = (root / "apps/agent/prompts" / spec.prompt_names[stage]).read_text(encoding="utf-8")
    if model not in budget.prices[provider]:
        return model, system, None
    wire = anthropic_client.proposal_schema() if stage == "draft" else openai_client.REVIEW_SCHEMA
    size = data_bytes + counted_bytes(system, canonical_json(wire))
    if review_upper_bound:
        size += len(',"untrusted_proposal":') + MAX_PROPOSAL_BYTES
    return model, system, budget.reserve(provider, model, size)


def trusted_manifest(root, impact, platform):
    expected = os.environ.get("SYNC_INSPECT_DIGEST")
    if not expected and platform is not None:
        from automation.sync.inspect import inspect
        with tempfile.TemporaryDirectory(prefix="verify-sync-") as work:
            pinned = inspect(platform, impact["repository"], impact["head"], root,
                             Path(work) / "inspect", impact["batch_date"])
        expected = manifest_digest(pinned)
    verify_manifest(impact, expected)
    return expected


def checked_payload(run_dir, root, impact, expected, doc, bundle):
    evidence = fresh_evidence(run_dir, root, impact, expected)
    return evidence.checked_payload(doc, bundle, DOCS_SYNC.payload)


def proposal_directory(spec):
    directory = ATLAS / "proposals"
    return directory / spec.result_namespace if spec.result_namespace else directory


def artifact_names(impact, doc, *, spec=DOCS_SYNC):
    stem = f"{impact['batch_date']}-{document_slug(doc['doc_id'])}"
    return tuple(proposal_directory(spec) / f"{stem}{suffix}.json"
                 for suffix in ("", ".review", ".receipt"))


def batch_refs(root, *, spec=DOCS_SYNC):
    prefix = "refs/remotes/origin/"
    default = prefix + os.environ.get("HUB_DEFAULT_BRANCH", "main")
    refs = [default] if git(root, "show-ref", "--verify", "--quiet", default, check=False) == 0 else ["HEAD"]
    if spec.open_branches_env and (path := os.environ.get(spec.open_branches_env)):
        branches = Path(path).read_text(encoding="utf-8").splitlines()
    else:
        branches = [ref.removeprefix(prefix) for ref in git(
            root, "for-each-ref", "--format=%(refname)", prefix + spec.batch_ref_prefix
        ).splitlines()]
    refs.extend(prefix + branch for branch in sorted(set(branches), reverse=True)
                if spec.matches_branch(branch))
    return refs


def read_batch_results(root, refs, impact, doc, *, spec=DOCS_SYNC):
    slug = document_slug(doc["doc_id"])
    directory = proposal_directory(spec).as_posix()
    pattern = re.compile(rf"{re.escape(directory)}/\d{{4}}-\d{{2}}-\d{{2}}-{re.escape(slug)}\.receipt\.json")
    for ref in refs:
        if git(root, "rev-parse", "--verify", ref, check=False):
            continue
        paths = git(root, "ls-tree", "-r", "--name-only", ref, "--", directory).splitlines()
        for path in reversed(paths):
            if pattern.fullmatch(path):
                receipt = read_ref_json(root, ref, Path(path))
                if isinstance(receipt, dict) and receipt.get("input_hash") == impact["input_hash"]:
                    stem = path.removesuffix(".receipt.json")
                    yield (read_ref_json(root, ref, Path(stem + ".json")),
                           read_ref_json(root, ref, Path(stem + ".review.json")))


def read_optional(path):
    check_location(path, allow_missing=True)
    return vc.read_json(path) if path.exists() else None


def reusable(entry, value):
    return (entry is not None and value is not None and entry["outcome"] == "succeeded"
            and entry["result_hash"] == vc.proposal_hash(value))


class DraftRun:
    def __init__(self, run_dir, root, impact, expected, keys, client_factory, *, spec=DOCS_SYNC):
        self.spec = spec
        self.run_dir, self.expected = run_dir, expected
        self.root, self.impact, self.keys = root, impact, keys
        self.owner = reservation_owner()
        self.out = run_dir / spec.draft_directory
        self.journal = self.out / "journal.jsonl"
        self.local = local_entries(self.journal)
        self.tip = remote_journal_tip(root)
        self.remote = journal_history(root, self.tip)
        self.entries = self.remote.copy()
        self.budget = Budget(root, self.entries)
        # The journal as the reserve step left it, before this run settled any call.
        self.reserved_budget = Budget(root, self.remote)
        for key, entry in self.local.items():
            prior = self.remote.get(key)
            if prior is None or (prior != entry and not settles(prior, entry, self.budget.prices)):
                raise ValueError("conflicting usage journal entries")
            self.entries[key] = entry
        self.limit, self.max_bytes = limits(spec=spec)
        self.client_factory = client_factory
        self.refs = batch_refs(root, spec=spec)

    def keep(self, entry):
        key = entry["job_id"]
        write_entry(self.journal, self.local, entry)
        self.local[key] = self.entries[key] = entry

    def existing_entry(self, doc, stage):
        entry = find_entry(self.entries, self.impact, doc, stage, spec=self.spec)
        if entry and entry["outcome"] == "reserved" and self.owner and (
            entry.get("reservation_owner") == self.owner and entry["job_id"] not in self.local
        ):
            return None
        return entry

    def run_call(self, stage, doc, bundle, validator, save, *, proposal=None):
        provider, _, adapter = PROVIDERS[stage]
        try:
            evidence = fresh_evidence(self.run_dir, self.root, self.impact, self.expected)
            payload, sensitivity = evidence.checked_payload(doc, bundle, self.spec.payload)
        except InputTooLarge:
            return None, "input_too_large"
        except (OSError, ValueError, KeyError, TypeError):
            return None, "source_unavailable"
        raw = canonical_json(payload)
        if counted_bytes(raw) > self.max_bytes:
            return None, "input_too_large"
        if proposal is not None:
            if counted_bytes(canonical_json(proposal)) > MAX_PROPOSAL_BYTES:
                return None, "input_too_large"
            payload["untrusted_proposal"] = proposal
        data = canonical_json(payload)
        model, system, estimate = call_estimate(self.root, self.budget, stage, data, spec=self.spec)
        if estimate is None:
            return None, "no_price"
        key = job_id(self.impact, doc, stage, spec=self.spec)
        reservation = self.remote.get(key)
        if reservation is None:
            allocated = sum(entry["provider"] == provider and entry.get("reservation_owner") == self.owner
                            for entry in self.remote.values()) if self.owner else 0
            if allocated >= self.limit:
                return None, "doc_limit"
            bound = estimate
            if stage == "review":
                _, _, bound = call_estimate(self.root, self.budget, stage, raw, review_upper_bound=True, spec=self.spec)
            reason = ("reservation_unconfirmed" if self.spec.budget_allows(self.reserved_budget, provider, bound, now().date())
                      else "budget_exceeded")
            return None, reason
        reserve = amount(reservation["estimated_usd"])
        billing_day = self.budget.days[provider]
        if (
            reservation["outcome"] != "reserved" or reservation.get("reservation_owner") != self.owner
            or not self.owner or reservation.get("inspection_digest") != self.expected
            or reservation["provider"] != provider or reservation["model"] != model
            or reservation["sensitivity"] != sensitivity or amount(float(estimate)) > reserve
        ):
            return None, "reservation_unconfirmed"
        if not self.spec.recheck_send_budget:
            self.keep(reservation)
        try:
            confirmed = journal_history(self.root, remote_journal_tip(self.root))
            today = now().date()
            if find_entry(confirmed, self.impact, doc, stage, spec=self.spec) != reservation or (
                cycle_start(usage_date(reservation), billing_day) != cycle_start(today, billing_day)
            ):
                return None, "reservation_unconfirmed"
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return None, "reservation_unconfirmed"
        if not self.spec.enabled(stage):
            return None, "disabled"
        if self.spec.recheck_send_budget:
            # The confirmed history already includes this reservation.
            if (self.spec.run_usd_cap is not None
                    and run_reserved_usd(confirmed, self.spec.job_kind, self.owner) > self.spec.run_usd_cap()):
                return None, "budget_exceeded"
            if not self.spec.budget_allows(Budget(self.root, confirmed), provider, Decimal(0), today):
                return None, "budget_exceeded"
            self.keep(reservation)
        observation = Exchange()
        try:
            with self.client_factory(provider, self.keys[stage], tuple(filter(None, self.keys.values())),
                                     observation) as client:
                result = adapter(client, model=model, system=system, data=data)
        except Exception:
            # The request may have reached the provider even if the SDK could not parse its response.
            result = Result(model, failure="validation_failed")
        single_call = len(result.usage) == 1 and result.usage[0].model == result.model == model and any(
            usage.input_tokens + usage.output_tokens + usage.cached_tokens + usage.cache_write_tokens
            for usage in result.usage
        )
        cost = 0
        reason = None
        try:
            for usage in result.usage:
                cost += usage_cost(self.budget.prices, provider, usage)
            if result.model not in self.budget.prices[provider]:
                raise KeyError("unpriced answering model")
        except KeyError:
            single_call = False
            result = replace(result, model="unpriced-model", value=None, failure="budget_exceeded")
            reason = "no_price"
        if not single_call:
            cost = max(cost, reserve)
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
        if value is not None:
            save(value)
        entry = journal_entry(self.impact, doc, provider, result, sensitivity, cost, output_hash, spec=self.spec)
        if single_call:
            entry["usage_scope"] = "single_call"
        for field in ("recorded_at", "reservation_owner", "inspection_digest"):
            entry[field] = reservation[field]
        self.keep(entry)
        return value, reason or result.failure

    def document(self, doc, bundle):
        target = self.out / document_slug(doc["doc_id"])
        check_location(target, allow_missing=True, directory=True)
        proposal_file = target / "proposal.json"
        verdict_file, missing_file = target / "verdicts.json", target / "missing-evidence.json"
        entry = self.existing_entry(doc, "draft")
        review_entry = self.existing_entry(doc, "review")
        # Materialize candidates once so the review can come from a different
        # copy of the same proposal, such as a later publication of its verdicts.
        committed = list(read_batch_results(self.root, self.refs, self.impact, doc, spec=self.spec))
        local_proposal = proposal = read_optional(proposal_file)
        if not reusable(entry, proposal):
            cached = self.cached_result(doc, "draft")
            proposal = next((value for value in (cached, *(item[0] for item in committed))
                             if reusable(entry, value)), None)
        if reusable(entry, proposal):
            validate_proposal(proposal, bundle)
            if proposal != local_proposal:
                write_json(proposal_file, proposal)
        elif entry is not None:
            return {"draft": entry.get("failure_reason_code", "already_attempted"), "review": "draft_unavailable"}
        elif committed:
            return {"draft": "already_attempted", "review": "draft_unavailable"}
        else:
            def validated(result):
                validate_proposal(result.value, bundle)
                return result.value
            proposal, reason = self.run_call("draft", doc, bundle, validated,
                                             lambda value: write_json(proposal_file, value))
            if reason:
                return {"draft": reason, "review": "draft_unavailable"}
        verdicts, missing = read_optional(verdict_file), read_optional(missing_file)
        local_review = review = ({"verdicts": verdicts, "missing_evidence": missing}
                                 if verdicts is not None and missing is not None else None)
        if not reusable(review_entry, review):
            cached = self.cached_result(doc, "review")
            review = next((value for value in (cached, *(item[1] for item in committed))
                           if reusable(review_entry, value)), None)

        def save_review(value):
            write_json(verdict_file, value["verdicts"])
            write_json(missing_file, value["missing_evidence"])

        if reusable(review_entry, review):
            validate_review(review["verdicts"], review["missing_evidence"], proposal, review_entry["model"])
            if review != local_review:
                save_review(review)
        elif review_entry is not None:
            return {"draft": "succeeded", "review": review_entry.get("failure_reason_code", "already_attempted")}
        elif not self.keys["review"]:
            return {"draft": "succeeded", "review": "openai_key_missing"}
        else:
            review, reason = self.run_call(
                "review", doc, bundle,
                lambda result: bind_review(result.value, proposal, result.model),
                save_review, proposal=proposal,
            )
            if reason:
                return {"draft": "succeeded", "review": reason}
        return {"draft": "succeeded", "review": "succeeded"}

    def cached_result(self, doc, stage):
        if self.tip:
            return read_ref_json(self.root, self.tip, result_path(self.impact, doc, stage, spec=self.spec))


def draft(run_dir, root, *, platform=None, client_factory=provider_client, spec=DOCS_SYNC):
    out = run_dir / spec.draft_directory
    check_location(out, allow_missing=True, directory=True)
    if os.environ.get("EXTERNAL_LLM_ENABLED") != "true":
        return status(out, "skipped", reason="disabled")
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return status(out, "skipped", reason="anthropic_key_missing")
    if not spec.enabled("draft"):
        return status(out, "skipped", reason="disabled")

    out.mkdir(parents=True, exist_ok=True)
    try:
        impact = read_impact(run_dir)
        if impact["decision"] != spec.impact_decision:
            return status(out, "skipped", reason="no_publish")
        bundles = bundles_in(run_dir, impact)
        evidence = Evidence(run_dir, root, impact)
        expected = trusted_manifest(root, impact, platform)
        keys = {"draft": key, "review": os.environ.get("OPENAI_API_KEY")}
        _, max_bytes = limits(spec=spec)
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation, subprocess.SubprocessError):
        return status(out, "skipped", reason="source_unavailable")

    ready, documents = [], {}
    for doc in impact["documents"]:
        bundle = bundles[doc["doc_id"]]
        try:
            evidence.validate_bundle(doc, bundle)
            if not spec.accepts(doc):
                continue
            payload = spec.payload(evidence, doc, bundle)
            if counted_bytes(canonical_json(payload)) > max_bytes:
                documents[doc["doc_id"]] = {"draft": "input_too_large", "review": "draft_unavailable"}
            else:
                ready.append((doc, bundle))
        except SourceDenied:
            if spec.accepts(doc):
                documents[doc["doc_id"]] = {"draft": "source_denied", "review": "draft_unavailable"}
        except InputTooLarge:
            documents[doc["doc_id"]] = {"draft": "input_too_large", "review": "draft_unavailable"}
        except (OSError, ValueError, KeyError, TypeError):
            if spec.accepts(doc):
                documents[doc["doc_id"]] = {"draft": "source_unavailable", "review": "draft_unavailable"}

    if ready:
        try:
            run = DraftRun(run_dir, root, impact, expected, keys, client_factory, spec=spec)
        except (OSError, ValueError, KeyError, TypeError, InvalidOperation, subprocess.SubprocessError):
            return status(out, "skipped", reason="reservation_unconfirmed", documents=documents)
    for doc, bundle in ready:
        try:
            outcome = run.document(doc, bundle)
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
    parser.add_argument("--platform-repo", type=Path, help="Pinned platform checkout for direct runs")
    args = parser.parse_args()
    try:
        result = draft(args.run_dir.absolute(), args.hub_root.resolve(), platform=args.platform_repo)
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
