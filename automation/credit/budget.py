"""Reserve capacity for the daily sync when assessing spare credit."""

import os
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from automation.sync.draft import PROVIDERS, call_estimate_bytes, limits
from automation.sync.journal import Budget, amount, cycle_start, usage_date

DAILY_TICKS = 2
DEFAULT_DAILY_HOLDBACK = {"anthropic": 5, "openai": 2}
DEFAULT_RUN_DOCS = 2


def env_amount(name, default):
    try:
        return amount(os.environ.get(name) or default)
    except InvalidOperation as exc:
        raise ValueError(f"invalid amount for {name}") from exc


def run_limits():
    documents = int(os.environ.get("SPARE_MAX_DOCS_PER_RUN") or DEFAULT_RUN_DOCS)
    if documents < 0:
        raise ValueError("invalid spare-credit document limit")
    return min(documents, DEFAULT_RUN_DOCS), env_amount("SPARE_MAX_USD_PER_RUN", 15)


class CreditBudget:
    def __init__(self, root, entries):
        try:
            self._budget = Budget(root, entries)
        except InvalidOperation as exc:
            raise ValueError("invalid daily sync budget amount") from exc
        self.per_day = {
            provider: env_amount(f"SPARE_HOLDBACK_{provider.upper()}_USD_PER_DAY", default)
            for provider, default in DEFAULT_DAILY_HOLDBACK.items()
        }
        sync_docs, max_bytes = limits()
        # Quote the maximum input size until the audit payload builder is wired.
        self.quotes = {}
        self.sync_day = {}
        for stage, (provider, _, _) in PROVIDERS.items():
            model, _, quote = call_estimate_bytes(
                root, self._budget, stage, max_bytes, review_upper_bound=stage == "review",
            )
            if quote is None:
                raise ValueError(f"missing price for the configured {provider} model")
            self.quotes[provider] = quote
            self.sync_day[provider] = DAILY_TICKS * sync_docs * self._budget.reserve(provider, model, max_bytes)

    def monthly_holdback(self, provider, today):
        day = self._budget.days[provider]
        start = cycle_start(today, day)
        # Thirty-two days from the start always lands in the next billing cycle.
        next_start = cycle_start(start + timedelta(days=32), day)
        return self.per_day[provider] * (next_start - today).days + self.sync_day[provider]

    def allows(self, provider, cost, today):
        return self.allows_run({provider: cost}, today)

    def allows_run(self, costs, today):
        budget = self._budget
        starts = {provider: cycle_start(today, budget.days[provider]) for provider in costs}
        monthly = dict.fromkeys(costs, Decimal(0))
        dev = Decimal(0)
        for entry in budget.entries.values():
            cost = amount(entry["estimated_usd"])
            dev += cost
            provider = entry["provider"]
            if provider in starts and usage_date(entry) >= starts[provider]:
                monthly[provider] += cost
        return dev + sum(costs.values()) + sum(self.sync_day.values()) <= budget.cap and all(
            monthly[provider] + cost + self.monthly_holdback(provider, today) <= budget.limits[provider]
            for provider, cost in costs.items()
        )
