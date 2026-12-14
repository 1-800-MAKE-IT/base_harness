# Contracts: `testing/`, the fake Bedrock server (WP2)

`base_harness.testing` is shipped test support. Downstream projects use it to test their
own agents offline.

- It is **standard library only** (`http.server`, `threading`, `json`, `hashlib`, …). It
  imports no other `base_harness` package.
- No other library package may import it (architecture test). `harness_graphs` imports
  it only in `simulation.py` and tests (graphs.md).
- It must never contact the network beyond `127.0.0.1`.
- Its errors subclass `AssertionError` (`FakeBedrockError`), never `HarnessError`, so
  pytest reports them as test failures.

The code that landed for WP2 is the truth for this file; the protocol validator is the
G0 delta (implemented, G2 review pending), marked *(delta)*.

## Wire facts, verified against `anthropic` 2.20.0

The full research notes are in `.scratch/research/anthropic-sdk-bedrock.md`.

**Mantle client** (`AsyncAnthropicBedrockMantle`):
- Default base URL is `https://bedrock-mantle.{region}.api.aws/anthropic`.
  `messages.create` and `stream` send `POST {base_url}/v1/messages`, so with
  `base_url="http://127.0.0.1:<port>/anthropic"` the path is `/anthropic/v1/messages`.
  The fake server requires the `/anthropic` prefix, so a wrong base URL fails as it
  would against real Bedrock.
- The body is the first-party Messages body. Headers include `anthropic-version` and
  `Authorization: AWS4-HMAC-SHA256 Credential=<key>/<date>/<region>/bedrock-mantle/aws4_request, ...`
  plus `X-Amz-Date`. Bedrock API keys arrive as `Authorization: Bearer <token>`.
- SigV4 signing works offline with dummy credentials (`AWS_ACCESS_KEY_ID`,
  `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`) because `anthropic[bedrock]` (botocore) is
  installed.
- Streaming is SSE (`text/event-stream`, `Transfer-Encoding: chunked`, one HTTP chunk
  per frame). Event order:

```
event: message_start         data: {"type":"message_start","message":{"id":..,"type":"message","role":"assistant","model":..,"content":[],"stop_reason":null,"stop_sequence":null,"usage":{"input_tokens":N,"output_tokens":1,"cache_creation_input_tokens":N,"cache_read_input_tokens":N}}}
event: ping                  data: {"type":"ping"}
event: content_block_start   data: {"type":"content_block_start","index":i,"content_block":{"type":"text","text":""}}
event: content_block_delta   data: {"type":"content_block_delta","index":i,"delta":{"type":"text_delta","text":".."}}
event: content_block_stop    data: {"type":"content_block_stop","index":i}
event: message_delta         data: {"type":"message_delta","delta":{"stop_reason":"tool_use","stop_sequence":null},"usage":{"output_tokens":N}}
event: message_stop          data: {"type":"message_stop"}
```

- **Thinking blocks** start with `{"type":"thinking","thinking":"","signature":""}`, then
  two `thinking_delta`s and one `signature_delta`.
- **Tool use blocks** start with `{"type":"tool_use","id":..,"name":..,"input":{}}`, then
  two `input_json_delta` chunks.
- **Refusals**: `message_delta.delta` also carries `stop_details` (`{"type": "refusal",
  "category": .., "explanation": ..}`).
- Every event shape is verified by round-tripping through the real SDK
  (`stream.get_final_message()`).

**`AsyncAnthropicBedrock`** (bedrock-runtime):
- `POST /model/{model}/invoke` with `anthropic_version` in the body, and `model` and
  `stream` removed. SigV4 service `bedrock`.
- Its streaming (`invoke-with-response-stream`) uses the AWS binary eventstream, which
  the fake server does **not** simulate: it answers 404 with an explanation.

**Error statuses and retries.** The SDK maps 400, 401, 403, 404, 409, 413, 422, 429, 500,
503, 504 and 529 to typed exceptions. By default it retries 408, 409, 429, 5xx and
connection errors, honouring `retry-after-ms` (preferred) and `retry-after`, unless the
response carries `x-should-retry: false`. The harness creates its SDK clients with
`max_retries=0` and retries itself (models.md), so the fake server's retry headers are
read by `BedrockModelClient`, not by the SDK.

## Modules

| File | Contract |
|---|---|
| `testing_errors.py` | `FakeBedrockError(AssertionError)` (base), `ScriptExhaustedError`, `UnmatchedRequestError`, `InvalidSimulationError`, `EmptyJournalError`, `ServerNotStartedError`. No extra state; the message tells the test author what to change. |
| `wire_json.py` | `encode_wire_json(value) -> str`: compact, ASCII-only, key order preserved; accepts read-only mappings and tuples (values from a frozen `RecordedRequest`). |
| `recorded_request.py` | `EndpointKind = Literal["mantle", "bedrock_runtime"]`. `@dataclass(frozen=True, slots=True) class RecordedRequest{method, path (no query), header_names: frozenset[str] (lowercased), authorization_scheme: str \| None, body: Mapping[str, object] (deep-frozen: `MappingProxyType` and tuples), endpoint_kind}`. The `Authorization` value is **never stored**, only its first token. Helpers: `model_identifier -> str \| None` (property: the body `model`, or the URL-decoded path segment for bedrock-runtime), `is_streaming` (property), `system_text() -> str`, `tool_names() -> tuple[str, ...]`, `messages() -> tuple[Mapping, ...]`. Also `build_recorded_request(...)` and `freeze_json_object(mapping)`. |
| `request_journal.py` | `ServerFailureKind = Literal["protocol_violation", "script_exhausted", "simulation_error", "unexpected_exception"]` (`protocol_violation` *(delta)*, answered 400; the others 500). `@dataclass(frozen=True) class ServerFailure{kind, description}`. `describe_exception(error) -> str` (type, message, three innermost frames, one line). `class RequestJournal`, thread-safe and append-only: `record(request)`, `requests() -> tuple[RecordedRequest, ...]`, `last()` (raises `EmptyJournalError`), `count` (property), `record_failure(failure)`, `failures() -> tuple[ServerFailure, ...]`, `script_exhausted() -> bool`, `assert_no_failures()` (raises `FakeBedrockError` listing every failure), `clear()`. |
| `simulated_content.py` | `SimulatedUsage{input_tokens=25, output_tokens=10, cache_creation_input_tokens=0, cache_read_input_tokens=0}` with `as_wire_dict()`; `SimulatedToolCall{name, arguments, identifier=None}`; `ResponseIdentifierSequence` (thread-safe `toolu_fake_<n>` and `msg_fake_<n>`); `fake_signature(thinking)` (`"sig_" + sha256(thinking)[:24]`); `hashed_identifier`; block builders `text_block`, `thinking_block`, `tool_use_block`. Deterministic. |
| `simulated_responses.py` | Builders returning a fresh Messages API response dict: `text_response(text, *, model=None, stop_reason="end_turn", usage=None, thinking=None, identifiers=None)`; `tool_use_response(calls, *, model=None, text=None, thinking=None, usage=None, identifiers=None)` (`stop_reason="tool_use"`); `refusal_response(*, model=None, category="cyber", explanation=...)` (empty content, `stop_details`); `truncated_response(*, model=None, partial_text, usage=None)` (`max_tokens`). `model=None` omits `model`; the server fills in the requested one. |
| `simulated_errors.py` | `@dataclass(frozen=True) class SimulatedHttpError{status, error_type, message, retry_after_seconds=None}` with `response_body()` (`{"type":"error","error":{"type","message"}}`) and `response_headers()` (`retry-after` in whole seconds rounded up, and `retry-after-ms`). `standard_http_error(status, *, message=None, retry_after_seconds=None)` uses the API's error type for the status (429 → `rate_limit_error`, 529 → `overloaded_error`, …). |
| `simulated_policies.py` | `SimulatedResult = Mapping \| SimulatedHttpError`; `ResponseFactory = Callable[[RecordedRequest], SimulatedResult]`. `class SimulatedModelPolicy(Protocol)` (runtime-checkable): `respond(request) -> SimulatedResult`, called from handler threads. `respond_with(handler, request)` calls a policy or a factory. `ScriptedPolicy(responses)`: items in order (dict, error or factory), `remaining_count`, raises `ScriptExhaustedError` past the end. `RuleBasedPolicy(rules, fallback=None)`: first matching `(predicate, handler)` wins, else `fallback`, else `UnmatchedRequestError`. `RoutedPolicy(routes, *, default=None)`: the first marker substring (mapping order) found in `request.system_text()` wins; empty markers raise `InvalidSimulationError`. |
| `request_inspection.py` | Pure rule helpers: `last_tool_results(request) -> tuple[Mapping, ...]`, `available_tool_names(request) -> tuple[str, ...]`, `last_user_text(request) -> str`. |
| `server_sent_events.py` | `encode_message_as_event_frames(message) -> tuple[bytes, ...]` and `encode_message_as_events(message) -> bytes`, in the event order above (`ping` after `message_start`; `stop_details` in `message_delta` when present). Text in two deltas when longer than one character; thinking in two deltas plus a signature delta; tool input JSON in two chunks; other block types sent whole. Deterministic. |
| `messages_protocol_validation.py` *(delta)* | `find_protocol_violations(body: Mapping[str, object]) -> tuple[str, ...]`: pure, never raises on odd shapes; one readable message per violation, `()` when the body is valid; stable order (parameters, structure, empty content, tool pairing). It checks the structure and empty content itself and includes the violations of the two modules below. Rules below the table. |
| `conversation_turns.py` *(delta)* | `message_content_blocks(message) -> tuple[Mapping, ...]` (string content becomes one text block, none when empty). `ConversationTurn{role, first_index, last_index, blocks}` with `location` (`messages[3]` or `messages[3..4]`) and `blocks_of_type(type)`. `merge_into_turns(messages)` merges consecutive same-role messages into one turn, as the real API does. |
| `tool_pairing_validation.py` *(delta)* | `find_tool_pairing_violations(turns, declared_tool_names) -> list[str]`, over merged turns; messages name the turn location and the offending id. |
| `request_parameter_validation.py` *(delta)* | `find_parameter_violations(body) -> list[str]` and `declared_tool_names(body) -> frozenset[str] \| None` (`None` when the request declares no tools). |
| `request_routing.py` | `FakeRoute{endpoint_kind, operation}` (`messages`, `count_tokens`, `invoke`), `RouteRejection{status, error_type, message}`, `resolve_route(method, path)`: `POST /anthropic/v1/messages`, `POST /anthropic/v1/messages/count_tokens`, `POST /model/{model}/invoke`; `invoke-with-response-stream` → 404 explaining the eventstream is not simulated; anything else → 404 `not_found_error` listing the routes. |
| `request_authorization.py` | `authorization_rejection(authorization, *, endpoint_kind, region) -> str \| None`: rejects a missing header (proves the SDK signed), accepts `Bearer <token>`, accepts SigV4 only when the credential scope's region equals `region` and its service is `bedrock-mantle` (Mantle) or `bedrock` (runtime). Never stores or echoes the header value; does not verify the signature. |
| `http_replies.py` | `OutgoingHttpReply{status, headers, body_chunks, chunked}` with `with_header`; `json_reply`, `error_reply`, `event_stream_reply(frames)` (chunked); `reply_for_simulated_result(result, *, requested_model, stream)`. Header names lowercase. |
| `http_exchange.py` | `IncomingHttpRequest{method, target, headers, body}`. `FakeBedrockExchange(policy, journal, *, require_signed_requests, region, validate_protocol)`; `handle(request) -> OutgoingHttpReply` never raises. Steps below the table. |
| `http_transport.py` | `FakeBedrockHttpServer(exchange)`: `ThreadingHTTPServer` on `127.0.0.1:0`, daemon threads, backlog 128. `FakeBedrockRequestHandler`: HTTP/1.1 keep-alive; `Content-Length` bodies; chunked SSE replies flushed per frame. Subclassing the stdlib server classes is the only inheritance besides the errors. |
| `fake_bedrock_server.py` | `class FakeBedrockServer(policy: SimulatedModelPolicy, *, require_signed_requests: bool = True, region: str = "us-east-1", validate_protocol: bool = True)`. `start()` (at most once) and idempotent `stop()`; `with` and `async with` (the async exit stops in a worker thread). `is_serving() -> bool` (a method). Properties `port`, `base_url` (`http://127.0.0.1:<port>/anthropic`), `runtime_base_url` (`http://127.0.0.1:<port>`) and `journal`. Reading an address before `start()` raises `ServerNotStartedError`; a second `start()` or an empty region raises `InvalidSimulationError`. |
| `environment.py` | `fake_aws_environment() -> dict[str, str]`: `{"AWS_ACCESS_KEY_ID": "fake-access-key", "AWS_SECRET_ACCESS_KEY": "fake-secret-key", "AWS_REGION": "us-east-1"}`. `@contextmanager applied_fake_aws_environment()` sets them plus `AWS_EC2_METADATA_DISABLED=true`, removes `AWS_PROFILE`, `AWS_SESSION_TOKEN`, `AWS_SECURITY_TOKEN`, `AWS_BEARER_TOKEN_BEDROCK` and `ANTHROPIC_AWS_API_KEY`, and restores every touched variable on exit (also on error). Never reads or logs the previous values. Not thread-safe (`os.environ` is global). |
| `__init__.py` | Re-exports the public names, including `find_protocol_violations` *(delta)*. |

**`FakeBedrockExchange.handle`**, in order:
1. Route the request (unknown routes get a 404 error body), parse the body as a JSON
   object (otherwise 400 `invalid_request_error`) and record a `RecordedRequest` in the
   journal (also for requests refused next).
2. When `require_signed_requests`, refuse bad authorization with 403 `permission_error`.
3. When `validate_protocol` *(delta)*, run `find_protocol_violations(body)`. Any violation
   gives 400 `invalid_request_error` whose message joins the violations with `"; "`,
   plus a journal `ServerFailure(kind="protocol_violation")`. The policy is not
   consulted, so no scripted response is consumed.
4. `count_tokens` answers `{"input_tokens": max(1, body_bytes // 4)}`.
5. Otherwise ask the policy; a response dict gets `model` filled in when absent and goes
   out as JSON, or as SSE for streaming Mantle calls.

Every reply carries `request-id: req_fake_<n>`. Any exception while answering becomes a
journal `ServerFailure` and a 500 `api_error` with a short traceback summary. Every
fake-originated failure (500 and protocol 400) carries `x-should-retry: false`.

**Protocol rules** *(delta, R-F04)*. `find_protocol_violations` reports what the real API
would reject. **Consecutive same-role messages are legal** (the API merges them), so the
tool-pairing rules apply to merged turns (`conversation_turns`).
1. `messages` is not a list of message objects; `messages[0]` is not a user message (a
   leading `system`-role message is reported separately); a role other than `user`,
   `assistant` or `system`.
2. Empty content (missing, `""` or `[]`) in any message other than a final assistant
   message.
3. A `tool_use` id of an assistant turn without a matching `tool_result` in the
   immediately following turn, which must be a user turn; a final assistant turn holding
   any `tool_use`.
4. A `tool_result` whose id is not a `tool_use` id of the immediately preceding assistant
   turn.
5. Any other block before a `tool_result` block in a user turn.
6. Duplicate `tool_use` ids anywhere in the history.
7. A `tool_use` in the history naming a tool that the request does not declare (checked
   when the request declares tools).
8. More than 4 `cache_control` markers in total: system blocks, tool definitions, message
   blocks (including blocks nested in `tool_result` content) and 1 for a top-level
   `cache_control` (a `null` value is no marker).
9. `tool_choice.type` of `any` or `tool` (forced tool choice).
10. `temperature`, `top_p` or `top_k` present.
11. A tool definition name not matching `^[a-zA-Z0-9_-]{1,64}$`, or repeating an earlier
    tool's name.

## Tests

In `tests/unit/testing/` and `tests/integration/testing/`, with the **real**
`AsyncAnthropicBedrockMantle` and `AsyncAnthropicBedrock` clients against the server:
- `create` and `stream` with text, thinking (signature preserved) and tool use; multiple
  tool uses in one response; refusal `stop_details` through SSE;
- error statuses mapping to SDK exceptions; retry headers; `x-should-retry: false`;
- the journal capturing bodies and failures; unsigned and wrongly scoped requests
  rejected; bearer tokens accepted; script exhaustion reported; concurrent requests;
- *(delta)* `find_protocol_violations`: one known-bad body per rule, plus known-good
  bodies (a full tool loop, thinking blocks, a final assistant prefill); the server
  answering 400 and journaling a `protocol_violation` without consuming the script;
  `validate_protocol=False` turning the check off.
