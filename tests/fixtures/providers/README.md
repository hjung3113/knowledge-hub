# Provider HTTP fixtures

Every checked-in exchange except `live-success.json` is **synthetic**. The real pinned Claude and OpenAI SDKs send
requests to an HTTPX2 replay transport. The fixtures exercise success, schema-invalid JSON,
refusal, truncation, rate-limit retry, exhausted server retries and transport timeouts.
The Claude fallback fixture includes separate usage for both model attempts.

Each file has a `synthetic` boolean and an ordered `exchanges` array. Each exchange
has a request (method, path and expected JSON body fields) plus either a response
(status and JSON body) or a transport error (`timeout` or `connection`). Headers
are discarded. `__SOURCE_REVISION__` is substituted with the fixture run's Git SHA.

An approved live run can set `KH_PROVIDER_RECORD_DIR` to capture exchanges in the
same format with `synthetic: false`. Capture removes headers and redacts configured
credential values. Capture can contain the approved request and response text.
Review and minimize a capture before checking it in.

`anthropic/live-success.json` and `openai/live-success.json` come from manual run 46566750261 (2026-12-01). Request bodies keep only the fields replay checks; prompts, evidence and schemas were dropped. Response IDs and the thinking signature were replaced. Response text and reported usage are unchanged. The OpenAI usage reports cache writes that the client previously ignored.
