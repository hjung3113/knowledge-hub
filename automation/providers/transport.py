"""HTTP transport for bounded SDK calls and opt-in sanitized fixture capture."""

from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from automation.providers import HTTP_RETRIES, READ_TIMEOUT_SECONDS


def endpoint(request):
    return {"method": request.method, "path": request.url.path}


def sanitize(value, secrets):
    if isinstance(value, dict):
        return {
            sanitize(key, secrets): sanitize(item, secrets) for key, item in value.items()
            if key.lower().replace("_", "-") not in {
                "headers", "authorization", "proxy-authorization", "x-api-key",
                "api-key", "cookie", "set-cookie", "api-key-value", "fallback-credit-token",
            }
        }
    if isinstance(value, list):
        return [sanitize(item, secrets) for item in value]
    if isinstance(value, str):
        if value.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(value)
            except ValueError:
                pass
            else:
                cleaned = sanitize(parsed, secrets)
                if cleaned != parsed:
                    return json.dumps(cleaned, ensure_ascii=False)
        for secret in secrets:
            value = value.replace(secret, "[redacted]")
    return value


class Exchange:
    def __init__(self):
        self.uncertain_attempts = 0
        self.exchanges = []


@contextmanager
def provider_client(provider, credential, credentials, observation, *, transport=None):
    import httpx2

    # SDK and transport debug logs can include payloads or credential metadata.
    for name in ("anthropic", "openai", "httpx", "httpx2", "httpcore", "httpcore2"):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)

    directory = os.environ.get("KH_PROVIDER_RECORD_DIR")

    class Transport(httpx2.HTTPTransport):
        def handle_request(self, request):
            record = {"request": endpoint(request)}
            if directory:
                record["request"]["body"] = sanitize(json.loads(request.content), credentials)
                observation.exchanges.append(record)
            try:
                response = (transport.handle_request(request) if transport is not None
                            else super().handle_request(request))
                if response.status_code >= 500 or response.status_code in {408, 409}:
                    observation.uncertain_attempts += 1
                if directory:
                    response.read()
                    try:
                        body = response.json()
                    except ValueError:
                        body = None
                    record["response"] = {"status": response.status_code, "body": sanitize(body, credentials)}
                return response
            except httpx2.TransportError as exc:
                observation.uncertain_attempts += 1
                if directory:
                    record["error"] = "timeout" if isinstance(exc, httpx2.TimeoutException) else "connection"
                raise

        def close(self):
            if transport is not None:
                transport.close()
            super().close()

    if provider == "anthropic":
        from anthropic import Anthropic, DefaultHttpxClient
        sdk = Anthropic
        options = {"base_url": "https://api.anthropic.com", "open_telemetry": False}
    else:
        from openai import DefaultHttpxClient, OpenAI
        sdk = OpenAI
        options = {"base_url": "https://api.openai.com/v1"}
    try:
        with sdk(api_key=credential, max_retries=HTTP_RETRIES,
                 timeout=httpx2.Timeout(READ_TIMEOUT_SECONDS, connect=5.0, write=30.0, pool=5.0),
                 http_client=DefaultHttpxClient(transport=Transport(retries=0), trust_env=False,
                                               follow_redirects=False),
                 **options) as client:
            yield client
    finally:
        if directory and observation.exchanges:
            path = Path(directory) / provider
            try:
                path.mkdir(parents=True, exist_ok=True)
                file = path / f"{uuid4().hex}.json"
                with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                               "w", encoding="utf-8") as stream:
                    json.dump({"synthetic": False, "exchanges": observation.exchanges}, stream,
                              ensure_ascii=True, indent=2)
                    stream.write("\n")
            except OSError:
                logging.getLogger(__name__).warning("Provider fixture could not be recorded.")


def replay_fixture(path, *, substitutions=None, requests=None):
    """Return an HTTPX2 replay transport and an assertion that every exchange ran."""
    import httpx2

    def substitute(value):
        if isinstance(value, dict):
            return {key: substitute(item) for key, item in value.items()}
        if isinstance(value, list):
            return [substitute(item) for item in value]
        if isinstance(value, str):
            for marker, replacement in (substitutions or {}).items():
                value = value.replace(marker, replacement)
        return value

    exchanges = substitute(json.loads(path.read_text(encoding="utf-8")))["exchanges"]
    remaining = iter(exchanges)
    count = 0
    mismatches = []

    def check_subset(expected, actual):
        if isinstance(expected, dict):
            return isinstance(actual, dict) and all(
                key in actual and check_subset(value, actual[key]) for key, value in expected.items()
            )
        return expected == actual

    def handle(request):
        nonlocal count
        exchange = next(remaining, None)
        if exchange is None:
            mismatches.append("unexpected SDK HTTP request")
            raise AssertionError(mismatches[-1])
        count += 1
        record = dict(endpoint(request), body=json.loads(request.content))
        if not check_subset(exchange["request"], record):
            mismatches.append("SDK HTTP request did not match fixture")
            raise AssertionError(mismatches[-1])
        if requests is not None:
            requests.append(record)
        if "error" in exchange:
            if exchange["error"] == "timeout":
                raise httpx2.ReadTimeout("synthetic timeout", request=request)
            raise httpx2.ConnectError("synthetic connection error", request=request)
        response = exchange["response"]
        # No response headers are retained. Bound SDK retries in synthetic tests.
        return httpx2.Response(response["status"], json=response["body"], headers={"retry-after-ms": "1"})

    def complete():
        if mismatches:
            raise AssertionError(mismatches[0])
        if count != len(exchanges):
            raise AssertionError("SDK did not consume every fixture exchange")

    return httpx2.MockTransport(handle), complete
