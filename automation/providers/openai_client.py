"""OpenAI Responses structured evidence review."""

from automation.collectors.bundle import vc
from automation.providers import OUTPUT_TOKENS, Result, Usage, call_sdk

DEFAULT_MODEL = "gpt-6.2-sol"


def object_schema(**properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def array_schema(items):
    return {"type": "array", "items": items}


STRING = {"type": "string"}
INTEGER = {"type": "integer"}
NULLABLE_TEXT = {"type": ["string", "null"]}
REVIEW_SCHEMA = object_schema(
    verdicts=array_schema(object_schema(
        section_index=INTEGER, claim_index=INTEGER,
        verdict={"type": "string", "enum": ["verified", "needs_revision", "unknown", "blocked"]},
        source_refs=array_schema(STRING), note=STRING, suggested_correction=NULLABLE_TEXT,
    )),
    missing_evidence=array_schema(STRING),
)


def review_claims(client, *, model, system, data, max_tokens=OUTPUT_TOKENS):
    import openai

    response, failure = call_sdk(openai, lambda: client.responses.create(
        model=model, input=[{"role": "developer", "content": system}, {"role": "user", "content": data}],
        max_output_tokens=max_tokens, text={"format": {"type": "json_schema", "name": "evidence_review",
                                                      "schema": REVIEW_SCHEMA, "strict": True}},
        store=False,
    ), model)
    if failure:
        return failure
    model = response.model
    reported = response.usage
    usage = ()
    if reported is not None:
        # input_tokens includes cache reads and writes; writes bill at the cache-write rate.
        details = reported.input_tokens_details
        cached, written = details.cached_tokens, details.cache_write_tokens or 0
        usage = (Usage(model, reported.input_tokens - cached - written, reported.output_tokens, cached, written),)
    if response.status == "incomplete":
        reason = response.incomplete_details.reason if response.incomplete_details else None
        failure = "provider_error" if reason == "content_filter" else "validation_failed"
        return Result(model, usage, failure=failure, uncertain_attempts=int(not usage))
    refused = any(item.type == "refusal" or (
        item.type == "message" and any(block.type == "refusal" for block in item.content)
    ) for item in response.output)
    if response.status != "completed" or refused:
        return Result(model, usage, failure="provider_error", uncertain_attempts=int(not usage))
    try:
        value = vc.parse_json(response.output_text)
        if not vc.Draft202012Validator(REVIEW_SCHEMA).is_valid(value):
            raise ValueError("invalid review response")
    except ValueError:
        return Result(model, usage, failure="validation_failed", uncertain_attempts=int(not usage))
    return Result(model, usage, value=value, uncertain_attempts=int(not usage))
