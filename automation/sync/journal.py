"""Usage journal parsing, cycle budgets, and read-only Git lookups."""

import calendar
import hashlib
import json
import os
import re
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from automation.collectors.bundle import vc
from automation.collectors._git import SHA_RE
from automation.providers import HTTP_RETRIES, OUTPUT_TOKENS, Usage
from automation.providers.anthropic_client import FALLBACK_MODELS
from automation.render import validate_shape
from automation.sync.artifacts import JOURNAL_RESULTS, check_location, managed_path
from automation.sync.hub_git import hub_git
from automation.sync.inputs import git
from automation.sync.job import DOCS_SYNC
from automation.sync.pages import document_slug

JOURNAL_BRANCH = "sync-journal"
JOURNAL_REF = f"refs/remotes/origin/{JOURNAL_BRANCH}"
REMOTE_JOURNAL_REF = f"refs/heads/{JOURNAL_BRANCH}"
KST = ZoneInfo("Asia/Seoul")
JOURNAL_PATH = re.compile(r"journal/\d{4}-(?:0[1-9]|1[0-2])\.jsonl")
BUDGETS = {"anthropic": 200, "openai": 100}


def now():
    return datetime.now(KST).replace(microsecond=0)


def amount(value):
    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError("invalid spend amount")
    return number


def run_reserved_usd(history, job_kind, owner):
    return sum(
        (amount(entry["estimated_usd"]) for entry in history.values()
         if entry["job_kind"] == job_kind and entry.get("reservation_owner") == owner),
        Decimal(0),
    )


def read_prices(root):
    return vc.read_json(root / "automation/policy/pricing.json")


def usage_cost(prices, provider, usage):
    rates = prices[provider][usage.model]
    total_input = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
    if total_input > 100_000 and "over_100k" in rates:
        rates = rates["over_100k"]
    return sum(
        amount(rates.get(rate, 0)) * tokens for rate, tokens in (
            ("input", usage.input_tokens), ("cache_read", usage.cached_tokens),
            ("cache_write", usage.cache_write_tokens), ("output", usage.output_tokens),
        )
    ) / 1_000_000


def usage_date(entry):
    if stamp := entry.get("recorded_at"):
        return datetime.fromisoformat(stamp).astimezone(KST).date()
    return date.fromisoformat(entry["batch_date"])


def job_id(impact, doc, stage, *, spec=DOCS_SYNC):
    digest = hashlib.sha256(doc["doc_id"].encode("utf-8")).hexdigest()
    return f"{spec.job_id_prefix}:{digest}:{impact['input_hash'].split(':')[1]}:{stage}"


def result_path(impact, doc, stage, *, spec=DOCS_SYNC):
    _, document_hash, input_hash, _ = job_id(impact, doc, stage, spec=spec).split(":")
    prefix = f"{spec.result_namespace}-" if spec.result_namespace else ""
    suffix = "proposal" if stage == "draft" else "review"
    return JOURNAL_RESULTS / f"{prefix}{document_hash}-{input_hash}.{suffix}.json"


def find_entry(entries, impact, doc, stage, *, spec=DOCS_SYNC):
    coordinates = (doc["doc_id"], impact["repository"], impact["head"], impact["base"])
    key = job_id(impact, doc, stage, spec=spec)
    if entry := entries.get(key):
        actual = (entry["doc_id"], entry["source_repository"], entry["source_revision"], entry.get("base_revision"))
        if entry["job_kind"] != spec.job_kind or actual != coordinates:
            raise ValueError("journal job coordinates do not match input")
        return entry
    # Old runs recorded a date and a truncated hash. Match their original
    # input revisions and document before using them to suppress a repeat.
    if spec.job_id_prefix != "sync":
        return None
    prefix = impact["input_hash"].split(":")[1][:16]
    for key, entry in entries.items():
        legacy = f"sync:{entry['batch_date']}:{document_slug(doc['doc_id'])}:{prefix}:{stage}"
        if key == legacy and entry["job_kind"] == spec.job_kind and (
            entry["doc_id"], entry["source_repository"], entry["source_revision"], entry.get("base_revision")
        ) == coordinates:
            return entry
    return None


def entry_json(entry):
    return json.dumps(entry, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


def reservation_owner():
    owner = f"{os.environ.get('GITHUB_RUN_ID', '')}:{os.environ.get('GITHUB_RUN_ATTEMPT', '')}"
    return owner if re.fullmatch(r"[0-9]+:[0-9]+", owner) else None


def _matches_reservation(reserved, entry):
    identity = (
        "job_id", "job_kind", "doc_id", "source_repository", "source_revision", "base_revision",
        "batch_date", "pr_numbers", "recorded_at", "provider", "sensitivity", "reservation_owner",
        "inspection_digest",
    )
    models = {reserved["model"], "unpriced-model"}
    if reserved["provider"] == "anthropic" and reserved["model"] in FALLBACK_MODELS:
        models.update(("claude-opus-4-8", "claude-opus-5"))
    return (
        reserved["outcome"] == "reserved" and bool(reserved.get("reservation_owner"))
        and entry["outcome"] in {"succeeded", "failed"}
        and all(reserved.get(key) == entry.get(key) for key in identity)
        and entry["model"] in models
    )


def settles(reserved, entry, prices):
    if not _matches_reservation(reserved, entry):
        return False
    cached = entry["cached_tokens"]
    written = entry.get("cache_write_tokens", 0)
    uncached = entry["input_tokens"] - cached - written
    if uncached < 0:
        return False
    claimed = amount(entry["estimated_usd"])
    model = entry["model"]
    if (
        entry.get("usage_scope") != "single_call" or model == "unpriced-model" or model != reserved["model"]
        or entry["input_tokens"] + entry["output_tokens"] == 0
    ):
        return claimed >= amount(reserved["estimated_usd"])
    usage = Usage(model, uncached, entry["output_tokens"], cached, written)
    try:
        expected = usage_cost(prices, entry["provider"], usage)
    except KeyError:
        return False
    # Match the JSON number produced by journal_entry without a tolerance.
    return claimed == Decimal(str(float(expected)))


def entries_from(text, *, history_prices=None):
    history = history_prices is not None
    entries = {}
    for line in text.splitlines():
        if line.strip():
            entry = vc.parse_json(line)
            validate_shape(entry, "usage_journal")
            prior = entries.get(entry["job_id"])
            if history and prior is None and entry.get("reservation_owner") and entry["outcome"] != "reserved":
                raise ValueError("journal settlement has no preceding reservation")
            if prior is not None:
                if not history:
                    raise ValueError("duplicate journal job ID")
                if not settles(prior, entry, history_prices):
                    if not _matches_reservation(prior, entry):
                        raise ValueError("duplicate journal job ID")
                    # Keep the reservation active when historical usage fails the check.
                    continue
            entries[entry["job_id"]] = entry
    return entries


def local_entries(path):
    check_location(path, allow_missing=True)
    return entries_from(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_entry(path, entries, entry):
    validate_shape(entry, "usage_journal")
    key = entry["job_id"]
    if key in entries and entries[key]["outcome"] != "reserved" and entries[key] != entry:
        raise ValueError("cannot replace a finalized usage entry")
    updated = dict(entries)
    updated[key] = entry
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".journal-",
                                         delete=False) as stream:
            temporary = Path(stream.name)
            stream.writelines(map(entry_json, updated.values()))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_ref_json(root, ref, path):
    spec = f"{ref}:{path.as_posix()}"
    if git(root, "cat-file", "-e", spec, check=False) != 0:
        return None
    if git(root, "cat-file", "-t", spec).strip() != "blob":
        return None
    return vc.parse_json(git(root, "show", spec))


def branch_entries(root, ref=JOURNAL_REF, *, commit=None):
    if commit is None:
        code = git(root, "show-ref", "--verify", "--quiet", ref, check=False)
        if code == 1:
            return {}
        if code:
            raise ValueError("usage journal ref could not be read")
        commit = git(root, "rev-parse", "--verify", ref).strip()
    files = {}
    seen = set()
    prices = read_prices(root)
    for line in git(root, "ls-tree", "-r", "-z", commit).split("\0"):
        if not line:
            continue
        metadata, path = line.split("\t", 1)
        relative = Path(path)
        if relative.parent == JOURNAL_RESULTS and managed_path(relative) and metadata.startswith("100644 blob "):
            continue
        if not JOURNAL_PATH.fullmatch(path) or not metadata.startswith("100644 blob "):
            raise ValueError("invalid journal branch path")
        text = git(root, "show", f"{commit}:{path}")
        entries = entries_from(text, history_prices=prices)
        if seen.intersection(entries) or any(usage_date(entry).isoformat()[:7] != path[8:15]
                                              for entry in entries.values()):
            raise ValueError("duplicate or misfiled journal entry")
        seen.update(entries)
        files[path] = text, entries
    return files


def remote_journal_tip(root):
    result = hub_git(root, "ls-remote", "--exit-code", "origin", REMOTE_JOURNAL_REF, check=False)
    if result.returncode == 2:
        return None
    fields = result.stdout.strip().split("\t")
    if result.returncode or len(fields) != 2 or not SHA_RE.fullmatch(fields[0]) or fields[1] != REMOTE_JOURNAL_REF:
        raise ValueError("remote usage journal could not be read")
    oid = fields[0]
    if hub_git(root, "cat-file", "-e", f"{oid}^{{commit}}", check=False).returncode:
        hub_git(root, "fetch", "--no-tags", "origin", REMOTE_JOURNAL_REF)
        if hub_git(root, "cat-file", "-e", f"{oid}^{{commit}}", check=False).returncode:
            raise ValueError("remote usage journal changed during read")
    return oid


def journal_history(root, tip):
    if tip is None:
        return {}
    return {key: entry for _, entries in branch_entries(root, commit=tip).values() for key, entry in entries.items()}


def cycle_start(today, day):
    def start(year, month):
        return date(year, month, min(day, calendar.monthrange(year, month)[1]))
    candidate = start(today.year, today.month)
    if candidate <= today:
        return candidate
    if today.month == 1:
        return start(today.year - 1, 12)
    return start(today.year, today.month - 1)


def billing_day(provider):
    day = int(os.environ.get(f"{provider.upper()}_BILLING_CYCLE_DAY") or 1)
    if not 1 <= day <= 31:
        raise ValueError("invalid billing cycle day")
    return day


class Budget:
    def __init__(self, root, entries):
        self.root = root
        self.prices = read_prices(root)
        self.entries = entries
        cap = os.environ.get("DEV_SPEND_CAP_USD") or "20"
        self.cap = Decimal("Infinity") if cap == "off" else amount(cap)
        self.limits = {
            provider: amount(os.environ.get(f"MONTHLY_{provider.upper()}_BUDGET_USD") or default)
            for provider, default in BUDGETS.items()
        }
        self.days = {provider: billing_day(provider) for provider in BUDGETS}

    def per_attempt(self, provider, model, text_bytes):
        # A byte-per-token estimate plus protocol and structured-output overhead.
        # Full price on input, or the default-lifetime cache write if that costs more.
        tokens = text_bytes + 2048

        def full_cost(name, input_tokens):
            uncached = usage_cost(self.prices, provider, Usage(name, input_tokens, OUTPUT_TOKENS))
            cached = usage_cost(self.prices, provider, Usage(name, 0, OUTPUT_TOKENS, cache_write_tokens=input_tokens))
            return max(uncached, cached)

        primary = full_cost(model, tokens)
        if provider == "anthropic" and model in FALLBACK_MODELS:
            # A fallback may receive the first hop's partial output.
            primary += max(full_cost(name, tokens + OUTPUT_TOKENS)
                           for name in ("claude-opus-4-8", "claude-opus-5"))
        return primary

    def reserve(self, provider, model, text_bytes):
        return self.per_attempt(provider, model, text_bytes) * (1 + HTTP_RETRIES)

    def allows(self, provider, reserve, today):
        start = cycle_start(today, self.days[provider])
        dev = monthly = Decimal(0)
        for entry in self.entries.values():
            cost = amount(entry["estimated_usd"])
            dev += cost
            if entry["provider"] == provider and usage_date(entry) >= start:
                monthly += cost
        return dev + reserve <= self.cap and monthly + reserve <= self.limits[provider]


def journal_entry(impact, doc, provider, result, sensitivity, cost, output_hash, *, spec=DOCS_SYNC):
    stage = "draft" if provider == "anthropic" else "review"
    entry = {
        "job_id": job_id(impact, doc, stage, spec=spec), "job_kind": spec.job_kind,
        "source_repository": impact["repository"], "source_revision": impact["head"],
        "base_revision": impact["base"], "batch_date": impact["batch_date"], "doc_id": doc["doc_id"],
        "pr_numbers": impact["pr_numbers"], "recorded_at": now().isoformat(),
        "provider": provider, "model": result.model,
        "input_tokens": sum(item.input_tokens + item.cached_tokens + item.cache_write_tokens for item in result.usage),
        "output_tokens": sum(item.output_tokens for item in result.usage),
        "cached_tokens": sum(item.cached_tokens for item in result.usage),
        "cache_write_tokens": sum(item.cache_write_tokens for item in result.usage),
        "estimated_usd": float(cost), "result_hash": output_hash, "sensitivity": sensitivity,
        "outcome": "failed" if result.failure else "succeeded",
    }
    if result.failure:
        entry["failure_reason_code"] = result.failure
    return entry
