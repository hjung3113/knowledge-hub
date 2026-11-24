# Provider HTTP fixtures

Every checked-in exchange is **synthetic**. The real pinned Claude and OpenAI SDKs send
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
Review and minimize a capture before checking it in. The first live run is pending.
