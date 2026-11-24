"""Claude Messages structured drafting."""

from automation.collectors.bundle import vc
from automation.providers import OUTPUT_TOKENS, Result, Usage, call_sdk
from automation.render import validate_shape

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5"}


def wire_schema(contract):
    """Keep only the structure supported by Claude's constrained decoder."""
    schema = {key: contract[key] for key in ("type", "const", "required", "additionalProperties")
              if key in contract}
    if "properties" in contract:
        schema["properties"] = {key: wire_schema(value) for key, value in contract["properties"].items()}
    if "items" in contract:
        schema["items"] = wire_schema(contract["items"])
    return schema


def proposal_schema():
    return wire_schema(vc.read_json(vc.SCHEMAS / "doc_proposal.schema.json"))


def tokens(model, usage):
    return Usage(model, usage.input_tokens, usage.output_tokens,
                 usage.cache_read_input_tokens or 0, usage.cache_creation_input_tokens or 0)


def draft_proposal(client, *, model, system, data, max_tokens=OUTPUT_TOKENS):
    import anthropic

    options = dict(model=model, max_tokens=max_tokens,
                   system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                   messages=[{"role": "user", "content": data}],
                   output_config={"effort": "medium", "format": {
                       "type": "json_schema", "schema": proposal_schema(),
                   }})
    if model in FALLBACK_MODELS:
        request = lambda: client.beta.messages.create(
            **options, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    else:
        request = lambda: client.messages.create(**options)
    response, failure = call_sdk(anthropic, request, model)
    if failure:
        return failure
    model = response.model
    iterations = getattr(response.usage, "iterations", None)
    if iterations and any(item.type == "fallback_message" for item in iterations):
        usage = tuple(tokens(item.model or model, item) for item in iterations)
    else:
        usage = (tokens(model, response.usage),)
    if response.stop_reason == "refusal":
        # Stop details may echo input. The journal records only the failure code.
        return Result(model, usage, failure="provider_error")
    if response.stop_reason != "end_turn":
        return Result(model, usage, failure="validation_failed")
    try:
        value = vc.parse_json(next(block.text for block in response.content if block.type == "text"))
        validate_shape(value, "doc_proposal")
    except (ValueError, StopIteration):
        return Result(model, usage, failure="validation_failed")
    return Result(model, usage, value=value)
