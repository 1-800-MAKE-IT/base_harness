# Contracts: `testing/`, the fake Bedrock server (WP2)

`base_harness.testing` is shipped test support. Downstream projects use it to test their
own agents offline.

- It is stdlib-only (`http.server`, `threading`, `json`), plus `base_harness.errors` and
  `base_harness.types`.
- No other library package may import it (architecture test).
- It must never contact the network beyond `127.0.0.1`.

## Wire facts, verified against `anthropic` 2.20.0

The full research notes are in `.scratch/research/anthropic-sdk-bedrock.md`.

**Mantle client** (`AsyncAnthropicBedrockMantle`):
- Default base URL is `https://bedrock-mantle.{region}.api.aws/anthropic`.
  `messages.create` and `stream` send `POST {base_url}/v1/messages`, so with
  `base_url="http://127.0.0.1:<port>/anthropic"` the path is `/anthropic/v1/messages`.
- The body is the first-party Messages body. Headers include `anthropic-version` and
  `Authorization: AWS4-HMAC-SHA256 ...` (SigV4, service `bedrock-mantle`) plus
  `X-Amz-Date`.
- SigV4 signing works offline with dummy credentials (`AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`) because `anthropic[bedrock]` (boto3/botocore) is
  installed.
- Streaming is plain SSE (`text/event-stream`), with these events:

```
event: message_start
data: {"type":"message_start","message":{"id":..,"type":"message","role":"assistant","model":..,"content":[],"stop_reason":null,"stop_sequence":null,"usage":{"input_tokens":N,"output_tokens":1,"cache_creation_input_tokens":N,"cache_read_input_tokens":N}}}
event: content_block_start   data: {"type":"content_block_start","index":i,"content_block":{"type":"text","text":""}}
event: content_block_delta   data: {"type":"content_block_delta","index":i,"delta":{"type":"text_delta","text":".."}}
event: content_block_stop    data: {"type":"content_block_stop","index":i}
event: message_delta         data: {"type":"message_delta","delta":{"stop_reason":"tool_use","stop_sequence":null},"usage":{"output_tokens":N}}
event: message_stop          data: {"type":"message_stop"}
```

- **Thinking blocks** start with `{"type":"thinking","thinking":"","signature":""}`, then
  `thinking_delta {thinking}` and `signature_delta {signature}`.
- **Tool use blocks** start with `{"type":"tool_use","id":..,"name":..,"input":{}}`,
  then one or more `input_json_delta {partial_json}`.
- The implementer must verify every event shape by round-tripping through the real SDK
  (`stream.get_final_message()`) in the tests.

**`AsyncAnthropicBedrock`** (bedrock-runtime):
- `POST /model/{model}/invoke` with `anthropic_version` in the body, and `model` and
  `stream` removed.
- Its streaming uses the AWS binary eventstream. That is **not** supported by the fake
  server; non-streaming invoke is.

**Error statuses.** The SDK maps 400, 401, 403, 404, 409, 413, 422, 429, 500, 503, 504
and 529 to typed exceptions. By default it retries 408, 409, 429, 5xx and connection
errors (`max_retries=2`).

## Modules

| File | Contract |
|---|---|
| `recorded_request.py` | `@dataclass(frozen=True, slots=True) class RecordedRequest`. Fields: `method: str`, `path: str`, `header_names: frozenset[str]` (lowercased), `authorization_scheme: str \| None` (the first token of `Authorization`, for example `AWS4-HMAC-SHA256`; **never store the header value**), `body: Mapping[str, object]` (parsed JSON, deep-frozen with MappingProxyType and tuples) and `endpoint_kind: Literal["mantle", "bedrock_runtime"]`. Helpers: `model_identifier` (property: from the body, or from the path for bedrock-runtime), `is_streaming` (property), `system_text() -> str`, `tool_names() -> tuple[str, ...]`, `messages() -> tuple[Mapping, ...]`. |
| `request_journal.py` | `class RequestJournal` is thread-safe and append-only. Members: `record(request)`, `requests() -> tuple[RecordedRequest, ...]`, `last() -> RecordedRequest` (raises `AssertionError` if empty), `count`, `clear()`. |
| `simulated_responses.py` | Pure builders for **response dicts** (the JSON a real Messages API returns):<br>- `text_response(text, *, model, stop_reason="end_turn", usage=None, thinking: str \| None = None)`;<br>- `tool_use_response(calls: Sequence[SimulatedToolCall], *, model, text: str \| None = None, thinking: str \| None = None, usage=None)`;<br>- `refusal_response(*, model, category="cyber", explanation="...")`;<br>- `truncated_response(*, model, partial_text)` (`stop_reason="max_tokens"`).<br>`SimulatedToolCall{name, arguments: Mapping, identifier: str \| None}` (ids are generated deterministically as `toolu_fake_<counter>` by a `ResponseIdentifierSequence` passed in, or derived from a hash). `SimulatedUsage{input_tokens=..., output_tokens=..., cache_creation_input_tokens=0, cache_read_input_tokens=0}`. A thinking block includes a deterministic fake `signature` (`"sig_" + sha256(thinking)[:24]`). |
| `simulated_errors.py` | `@dataclass(frozen=True) class SimulatedHttpError{status: int, error_type: str, message: str, retry_after_seconds: float \| None = None}`, which the server returns as `{"type":"error","error":{"type":..,"message":..}}` with the status code. |
| `simulated_policies.py` | `class SimulatedModelPolicy(Protocol)`: `respond(request: RecordedRequest) -> Mapping[str, object] \| SimulatedHttpError`. Implementations:<br>- `ScriptedPolicy(responses: Sequence[Mapping \| SimulatedHttpError \| Callable[[RecordedRequest], Mapping \| SimulatedHttpError]])` returns the responses in order and raises `ScriptExhaustedError`, a plain `AssertionError` subclass, when they run out; it is reported as HTTP 500 with a clear message plus a journal flag.<br>- `RuleBasedPolicy(rules: Sequence[tuple[Callable[[RecordedRequest], bool], SimulatedModelPolicy \| Callable]], fallback=None)`: the first matching predicate wins.<br>- `RoutedPolicy(routes: Mapping[str, SimulatedModelPolicy])` routes by a marker substring found in the system prompt text (for example the gate verifier's system prompt marker), with a default route.<br>- Helpers: `last_tool_results(request) -> tuple[Mapping, ...]` and `available_tool_names(request)`, for writing rule predicates. |
| `server_sent_events.py` | `encode_message_as_events(message: Mapping[str, object]) -> bytes` turns a full response dict into the SSE byte stream described above. Text arrives in two deltas when it is longer than one character, and tool input JSON arrives in two `input_json_delta` chunks, to exercise the SDK's accumulation. It is deterministic. |
| `fake_bedrock_server.py` | `class FakeBedrockServer`, a context manager (`__enter__` and `__exit__`, plus async `__aenter__` and `__aexit__`). Constructor: `(policy: SimulatedModelPolicy, *, require_signed_requests: bool = True, region: str = "us-east-1")`. It runs a `ThreadingHTTPServer` on `127.0.0.1:0` in a daemon thread. Properties: `base_url` (Mantle form, `http://127.0.0.1:<port>/anthropic`), `runtime_base_url` (bedrock-runtime form, `http://127.0.0.1:<port>`) and `journal: RequestJournal`. Routes:<br>- `POST <prefix>/v1/messages`: answered as JSON, or as SSE when `body["stream"]` is true. It also accepts `/v1/messages/count_tokens`, returning `{"input_tokens": len(json)/4}`.<br>- `POST /model/{model}/invoke`: answered as JSON.<br>- Anything else gets a 404 with an error body.<br>When `require_signed_requests` is true and the `Authorization` header is missing, it returns a 403 error, so tests prove the SDK signed the request. It sets a `request-id` response header (`req_fake_<n>`). The response `model` is filled in from the request when absent. Handler exceptions return a 500 with the traceback summary in the message, never hang. `stop()` is idempotent. |
| `environment.py` | `fake_aws_environment() -> dict[str, str]` returns `{"AWS_ACCESS_KEY_ID": "fake-access-key", "AWS_SECRET_ACCESS_KEY": "fake-secret-key", "AWS_REGION": "us-east-1"}`. `@contextmanager applied_fake_aws_environment()` sets them and removes any `AWS_PROFILE`, `AWS_SESSION_TOKEN`, `AWS_BEARER_TOKEN_BEDROCK` and `ANTHROPIC_AWS_API_KEY` for the duration, then restores the previous values. Tests use it so real credentials are never picked up. |
| `__init__.py` | Re-exports the public names. |

Tests, in `tests/unit/testing/` and `tests/integration/testing/`, use the **real**
`AsyncAnthropicBedrockMantle` and `AsyncAnthropicBedrock` clients against the server:
- `create` and `stream` with text, thinking (the signature is preserved) and tool use;
- multiple tool uses in one response;
- error statuses mapping to SDK exceptions;
- the journal capturing bodies;
- unsigned requests rejected;
- script exhaustion reported;
- concurrent requests.
