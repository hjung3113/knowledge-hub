"""Provider adapters. Third-party SDKs are loaded only when needed."""

from dataclasses import dataclass


HTTP_RETRIES = 0
READ_TIMEOUT_SECONDS = 600
OUTPUT_TOKENS = 16_000


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int  # uncached
    output_tokens: int
    cached_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class Result:
    model: str
    usage: tuple[Usage, ...] = ()
    value: dict | None = None
    failure: str | None = None
    uncertain_attempts: int = 0


def call_sdk(sdk, request, model):
    # Never surface exceptions containing provider bodies or request metadata.
    try:
        return request(), None
    except sdk.RateLimitError:
        return None, Result(model, failure="provider_error")
    except sdk.APIStatusError as exc:
        uncertain = 1 if exc.status_code >= 500 or exc.status_code in {408, 409} else 0
        return None, Result(model, failure="provider_error", uncertain_attempts=uncertain)
    except sdk.APITimeoutError:
        return None, Result(model, failure="timeout", uncertain_attempts=1)
    except sdk.APIConnectionError:
        return None, Result(model, failure="provider_error", uncertain_attempts=1)
    except sdk.APIError:
        return None, Result(model, failure="provider_error", uncertain_attempts=1)
