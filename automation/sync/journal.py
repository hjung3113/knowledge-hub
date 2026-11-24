"""Usage journal parsing, cycle budgets, and read-only Git lookups."""

import calendar
import json
import os
import re
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from automation.collectors.bundle import vc
from automation.providers import HTTP_RETRIES, OUTPUT_TOKENS, Usage
from automation.providers.anthropic_client import FALLBACK_MODELS
from automation.render import validate_shape
from automation.sync.artifacts import check_location
from automation.sync.inputs import git
from automation.sync.pages import document_slug

JOURNAL_BRANCH = "sync-journal"
JOURNAL_REF = f"refs/remotes/origin/{JOURNAL_BRANCH}"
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


def usage_date(entry):
    if stamp := entry.get("recorded_at"):
        return datetime.fromisoformat(stamp).astimezone(KST).date()
    return date.fromisoformat(entry["batch_date"])


def job_id(impact, doc, stage):
    prefix = impact["input_hash"].split(":")[1][:16]
    return f"sync:{impact['batch_date']}:{document_slug(doc['doc_id'])}:{prefix}:{stage}"


def entry_json(entry):
    return json.dumps(entry, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"


def entries_from(text):
    entries = {}
    for line in text.splitlines():
        if line.strip():
            entry = vc.parse_json(line)
            validate_shape(entry, "usage_journal")
            if entry["job_id"] in entries:
                raise ValueError("duplicate journal job ID")
            entries[entry["job_id"]] = entry
    return entries


def local_entries(path):
    check_location(path, allow_missing=True)
    return entries_from(path.read_text(encoding="utf-8")) if path.exists() else {}


def append(path, entry):
    validate_shape(entry, "usage_journal")
    with path.open("a", encoding="utf-8") as stream:
        stream.write(entry_json(entry))
        stream.flush()
        os.fsync(stream.fileno())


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
    for line in git(root, "ls-tree", "-r", "-z", commit).split("\0"):
        if not line:
            continue
        metadata, path = line.split("\t", 1)
        if not JOURNAL_PATH.fullmatch(path) or not metadata.startswith("100644 blob "):
            raise ValueError("invalid journal branch path")
        text = git(root, "show", f"{commit}:{path}")
        entries = entries_from(text)
        if seen.intersection(entries) or any(usage_date(entry).isoformat()[:7] != path[8:15]
                                              for entry in entries.values()):
            raise ValueError("duplicate or misfiled journal entry")
        seen.update(entries)
        files[path] = text, entries
    return files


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
        self.prices = vc.read_json(root / "automation/policy/pricing.json")
        self.entries = entries
        cap = os.environ.get("DEV_SPEND_CAP_USD") or "20"
        self.cap = Decimal("Infinity") if cap == "off" else amount(cap)
        self.limits = {
            provider: amount(os.environ.get(f"MONTHLY_{provider.upper()}_BUDGET_USD") or default)
            for provider, default in BUDGETS.items()
        }
        self.days = {provider: billing_day(provider) for provider in BUDGETS}

    def cost(self, provider, usage):
        rates = self.prices[provider][usage.model]
        total_input = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
        if total_input > 100_000 and "over_100k" in rates:
            rates = rates["over_100k"]
        return sum(
            amount(rates.get(rate, 0)) * tokens for rate, tokens in (
                ("input", usage.input_tokens), ("cache_read", usage.cached_tokens),
                ("cache_write", usage.cache_write_tokens), ("output", usage.output_tokens),
            )
        ) / 1_000_000

    def per_attempt(self, provider, model, text_bytes):
        # A byte-per-token estimate plus protocol and structured-output overhead.
        # Full price on input, plus the maximum 5-minute cache write premium.
        tokens = text_bytes + 2048

        def full_cost(name, input_tokens):
            uncached = self.cost(provider, Usage(name, input_tokens, OUTPUT_TOKENS))
            cached = self.cost(provider, Usage(name, 0, OUTPUT_TOKENS, cache_write_tokens=input_tokens))
            return max(uncached, cached)

        primary = full_cost(model, tokens)
        if provider == "anthropic" and model in FALLBACK_MODELS:
            # A fallback may receive the first hop's partial output.
            primary += max(full_cost(name, tokens + OUTPUT_TOKENS)
                           for name in ("claude-opus-4-8", "claude-opus-5"))
        return primary

    def allows(self, provider, per_attempt, today):
        start = cycle_start(today, self.days[provider])
        reserve = per_attempt * (1 + HTTP_RETRIES)
        dev = monthly = Decimal(0)
        for entry in self.entries.values():
            cost = amount(entry["estimated_usd"])
            dev += cost
            if entry["provider"] == provider and usage_date(entry) >= start:
                monthly += cost
        return dev + reserve <= self.cap and monthly + reserve <= self.limits[provider]


def journal_entry(impact, doc, provider, result, sensitivity, cost, output_hash):
    stage = "draft" if provider == "anthropic" else "review"
    entry = {
        "job_id": job_id(impact, doc, stage), "job_kind": "doc_sync_batch",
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
