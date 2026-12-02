"""Build pinned audit inputs and compare model findings with published claims."""

from collections import defaultdict
import json
import os
import re
import shutil
from types import MappingProxyType

from automation.credit.budget import CreditBudget, run_limits
from automation.credit.manifest import audit_manifest
from automation.credit.select import select_documents
from automation.render import storybook_fields
from automation.sync.artifacts import ATLAS, check_location, write_json
from automation.sync.draft import PROVIDERS, call_estimate, counted_bytes, limits
from automation.sync.evidence import (
    Evidence, InputTooLarge, SourceDenied, canonical_json, digest, excerpt, snapshot_directory, vc,
)
from automation.sync.job import JobSpec
from automation.sync.journal import Budget
from automation.sync.model_output import validate_proposal
from automation.sync.page_evidence import PageSource
from automation.sync.pages import document_slug
from scripts.source_refs import defining_git, git_fields, git_ref_key
from scripts.validate_docs import JSX_NODES, literal_attributes, starts_claim


def excerpt_path(run_dir, doc):
    return run_dir / "excerpts" / f"{document_slug(doc['doc_id'])}.json"


def payload_from_excerpts(evidence, doc, bundle, git_text):
    if set(git_text) != {source["ref"] for source in bundle["sources"] if source["kind"] == "git"}:
        raise ValueError("audit excerpt set does not match bundle")
    sources = []
    for source in bundle["sources"]:
        ref = source["ref"]
        text = (git_text[ref] if source["kind"] == "git"
                else canonical_json(evidence.snapshot_entry(source, "new")))
        if not isinstance(text, str) or digest(text) != source["content_hash"]:
            raise ValueError("audit excerpt hash does not match pin")
        sources.append({"ref": ref, "kind": source["kind"], "locator": source["locator"], "text": text})
    payload = {
        "doc_id": doc["doc_id"], "bundle_id": bundle["bundle_id"], "source_revision": bundle["revision"],
        "source_repository": bundle["repository"], "untrusted_cited_sources": sources,
    }
    if counted_bytes(canonical_json(payload)) > limits(spec=CREDIT_AUDIT)[1]:
        raise InputTooLarge("audit payload exceeds SYNC_MAX_INPUT_BYTES")
    return payload


def cited_payload(evidence, doc, bundle):
    """Load the prepared pinned excerpts inside Evidence.checked_payload."""
    path = excerpt_path(evidence.run_dir, doc)
    check_location(path)
    git_text = vc.read_json(path)
    if not isinstance(git_text, dict):
        raise ValueError("invalid audit excerpt set")
    return payload_from_excerpts(evidence, doc, bundle, git_text)


def credit_enabled(operation):
    if os.environ.get("SPARE_CREDIT_ENABLED") != "true" or os.environ.get("EXTERNAL_LLM_ENABLED") != "true":
        return False
    if operation == "publish":
        return all(os.environ.get(key) == "true" for key in ("SYNC_ANTHROPIC_KEY_PRESENT", "SYNC_OPENAI_KEY_PRESENT"))
    if operation in {"reserve", "reserve_review", "settle"}:
        return os.environ.get("SYNC_ANTHROPIC_KEY_PRESENT") == "true" and (
            operation != "reserve_review" or os.environ.get("SYNC_OPENAI_KEY_PRESENT") == "true"
        )
    if operation in {"draft", "review"}:
        return bool(os.environ.get("ANTHROPIC_API_KEY") and (
            operation == "draft" or os.environ.get("OPENAI_API_KEY")
        ))
    return False


CREDIT_AUDIT = JobSpec(
    job_kind="credit_use",
    job_id_prefix="credit",
    prompt_names=MappingProxyType({"draft": "audit-draft.md", "review": "audit-review.md"}),
    payload=cited_payload,
    impact_decision="skip",
    document_decision="unaffected",
    budget_allows=lambda budget, provider, cost, today: CreditBudget(budget.root, budget.entries).allows(
        provider, cost, today,
    ),
    document_limit=lambda: run_limits()[0],
    batch_ref_prefix="docs-audit/",
    branch_format="docs-audit/{date}",
    run_usd_cap=lambda: run_limits()[1],
    enablement=credit_enabled,
    recheck_send_budget=True,
    open_branches_env="CREDIT_AUDIT_OPEN_BRANCHES_FILE",
)


def prepare_inputs(root, run_dir, impact, specs, base_dir, snapshots, blobs, history, recorded_at, doc_limit):
    candidates = select_documents(impact, history, len(impact["documents"])) if doc_limit else []
    batch_date = recorded_at.date().isoformat()
    provisional = audit_manifest(impact, candidates, batch_date)
    bundle_dir = run_dir / "tree" / ATLAS / "bundles"
    bundle_dir.mkdir(parents=True)
    if candidates:
        for side in ("old", "new"):
            target = snapshot_directory(run_dir, provisional, side)
            shutil.copytree(base_dir, target)
            if views := snapshots.get("db_view"):
                # Carry the legacy hashes verified at the pin by inspection.
                path = target / vc.SNAPSHOT_TYPES["db_view"][0]
                data = vc.read_json(path)
                recorded = list(views["unresolved_view_changes"])
                if data.get("unresolved", []) != recorded:
                    write_json(path, dict(data, unresolved=recorded))

    bundle_ids = {spec["target_doc_id"]: spec["bundle_id"] for _, spec, _ in specs}
    evidence = Evidence(run_dir, root, provisional)
    budget = Budget(root, history)
    costs = dict.fromkeys((provider for provider, _, _ in PROVIDERS.values()), 0)
    selected = []
    for doc in provisional["documents"]:
        slug = document_slug(doc["doc_id"])
        path = bundle_dir / f"{slug}.json"
        if path.exists():
            raise ValueError("audit document slugs collide")
        sources = [dict(source["new"], classification=evidence.policy.get(
            vc.repository_key(source["new"]["repository"]),
        )) for source in doc["sources"]]
        bundle = {
            "target_doc_id": doc["doc_id"], "bundle_id": bundle_ids[doc["doc_id"]],
            "repository": provisional["repository"], "revision": provisional["head"],
            "collected_at": recorded_at.isoformat(), "sources": sources,
        }
        def build(checked_evidence, checked_doc, checked_bundle):
            git_text = {source["ref"]: excerpt(source, blobs, snapshots)
                        for source in checked_bundle["sources"] if source["kind"] == "git"}
            payload = payload_from_excerpts(checked_evidence, checked_doc, checked_bundle, git_text)
            return payload, git_text

        try:
            (payload, git_text), _ = evidence.checked_payload(doc, bundle, build)
        except (InputTooLarge, SourceDenied):
            continue
        data = canonical_json(payload)
        for stage, (provider, _, _) in PROVIDERS.items():
            _, _, cost = call_estimate(root, budget, stage, data, spec=CREDIT_AUDIT,
                                       review_upper_bound=stage == "review")
            if cost is None:
                raise ValueError("missing price for configured credit model")
            costs[provider] += cost
        write_json(path, bundle)
        write_json(excerpt_path(run_dir, doc), git_text)
        selected.append(doc)
        if len(selected) == doc_limit:
            break
    manifest = audit_manifest(impact, selected, batch_date)
    write_json(run_dir / "impact.json", manifest)
    return manifest, costs


def source_ref_key(fields):
    if fields["kind"] == "git":
        return git_ref_key(fields)
    if fields["kind"] == "storybook":
        return ("storybook", fields["storyId"], fields["rev"].lower(), fields.get("batchRev", fields["rev"]).lower())
    return None


def bundle_ref_keys(bundle):
    keys = {}
    for source in bundle["sources"]:
        if source["kind"] == "git":
            fields = git_fields(source)
        elif source["kind"] == "storybook":
            fields = storybook_fields(source)
        elif defining := defining_git(source):
            fields = git_fields(defining)
        else:
            continue
        keys[source["ref"]] = source_ref_key(fields)
    return keys


def normalize_text(text):
    return " ".join(text.split())


CONTEXT_PREFIX = "claim-context "


def claim_segments(page, node):
    kind = node["type"]
    name = node.get("name")
    if name in {"SourceRef", "EvidenceStatus"}:
        return
    if kind in {"text", "inlineCode"}:
        yield ("text" if kind == "text" else "code"), node["value"]
    elif kind == "break":
        yield "text", " "
    elif kind in {"paragraph", "heading", "listItem", "tableRow", "tableCell", "strong", "emphasis"}:
        for index, child in enumerate(child for child in node.get("children", ()) if not starts_claim(child)):
            if index and kind == "tableRow":
                yield "cell-boundary", " | "
            elif index and kind == "listItem":
                yield "block-boundary", " "
            yield from claim_segments(page, child)
    else:
        yield ("component" if kind in JSX_NODES else kind), page.resolved_text(node)[0]


def body_segments(page, claim):
    body = []
    for kind, value in claim_segments(page, claim):
        if kind == "text":
            if body and body[-1][0] == "text":
                value = body.pop()[1] + value
            value = re.sub(r"\s+", " ", value)
        body.append((kind, value))
    if body and body[0][0] == "text":
        body[0] = ("text", body[0][1].lstrip())
    if body and body[-1][0] == "text":
        body[-1] = ("text", body[-1][1].rstrip())
    return [(kind, value) for kind, value in body if kind != "text" or value]


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate claim context field")
    return fields


def proposal_claim_key(text):
    if not text.startswith(CONTEXT_PREFIX):
        return "plain", normalize_text(text)
    try:
        context = json.loads(text.removeprefix(CONTEXT_PREFIX), object_pairs_hook=unique_fields)
        return "context", canonical_json(context)
    except (ValueError, RecursionError):
        return None


def qualified_claim(page, claim, nodes):
    body = body_segments(page, claim)
    context, (_, claim_links), _ = page.claim_identity(claim, nodes[0])
    path, headings = context
    # Raw, separately bounded headings and labels retain their Markdown/MDX syntax.
    labels = [(kind, role, *resolved) for kind, _, label, enclosing in path
              for role, resolved in (("label", label), ("enclosing", enclosing)) if resolved]
    qualifiers = [re.sub(r"\s+#+$", "", re.sub(r"^#{1,6}\s+", "", text))
                  for _, (text, _), _ in headings]
    qualifiers.extend(text for _, _, text, _ in labels)
    body_text = normalize_text("".join(value for _, value in body))
    text = normalize_text(": ".join((*qualifiers, body_text))) if body_text else ""
    # The approval identity includes wrapper hashes and resolved link targets.
    # The proposal representation cannot bind those independently.
    comparable = (all(page.contexts[id(node)] == context for node in nodes)
                  and not any(scope for _, scope, _, _ in path)
                  and not claim_links and not any(links for _, _, _, links in labels)
                  and not any(links for _, (_, links), _ in headings))
    if not comparable:
        return text, None
    if not headings and not labels and len(body) == 1 and body[0][0] == "text":
        return text, ("plain", body_text)
    return text, ("context", canonical_json({
        "headings": [raw for _, (raw, _), _ in headings],
        "labels": [(kind, role, raw) for kind, role, raw, _ in labels],
        "body": body,
    }))


def compare_page(page_text, parsed, proposal, review, *, bundle):
    """Match a qualified page occurrence against a verified claim and its entire SourceRef set."""
    validate_proposal(proposal, bundle)
    ref_keys = bundle_ref_keys(bundle)
    verified, proposal_actions = set(), []
    for verdict in review["verdicts"]:
        section_index, claim_index = verdict["section_index"], verdict["claim_index"]
        claim = proposal["sections"][section_index]["claims"][claim_index]
        state = verdict["verdict"]
        if state in {"needs_revision", "unknown", "blocked"}:
            proposal_actions.append({
                "reason": state, "text": claim["text"], "source_refs": verdict["source_refs"],
                "section_index": section_index, "claim_index": claim_index,
            })
        elif state == "verified" and set(verdict["source_refs"]) == set(claim["source_refs"]):
            keys = frozenset(ref_keys.get(ref) for ref in claim["source_refs"])
            key = proposal_claim_key(claim["text"])
            if key is not None and keys and None not in keys:
                verified.add((key, keys))

    page = PageSource(page_text, parsed, jsx_headings=True)
    citations = defaultdict(list)
    nodes = defaultdict(list)
    claims = {}
    approvals = page.claim_approvals()
    for claim, element in page.elements():
        if element["name"] == "SourceRef":
            citations[id(claim)].append(literal_attributes(element))
        elif id(element) not in approvals:
            continue
        key = id(claim)
        claims[key] = claim
        nodes[key].append(element)
    actions = []
    for key, claim in claims.items():
        text, claim_key = qualified_claim(page, claim, nodes[key])
        refs = citations[key]
        if not text:
            continue
        identity = (claim_key, frozenset(source_ref_key(fields) for fields in refs))
        if identity not in verified:
            actions.append({"reason": "unsupported", "text": text, "source_refs": refs, "line": claim["line"]})
    return actions + sorted(proposal_actions, key=lambda item: (item["section_index"], item["claim_index"]))
