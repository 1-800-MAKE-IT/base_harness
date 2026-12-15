# Contracts: `testing/`, the fake Claude server (WP2)

`base_harness.testing` is shipped test support. Downstream projects use it to test their
own agents offline, whichever provider they use.

- `FakeClaudeServer` replaces only the unreachable service. It speaks the three wire
  surfaces the providers use (providers.md): the **Anthropic API**, **Bedrock Mantle**
  and **bedrock-runtime**. The real SDK clients, real authentication (dummy API keys and
  SigV4 with dummy AWS credentials), real HTTP, SSE and AWS eventstream all run.
- It is **standard library only** (`http.server`, `threading`, `json`, `hashlib`, …). It
  imports no other `base_harness` package.
- No other library package may import it (architecture test). `harness_graphs` imports
  it only in `simulation.py` and tests (graphs.md).
- It must never contact the network beyond `127.0.0.1`.
- Its errors subclass `AssertionError` (`FakeClaudeError`), never `HarnessError`, so
  pytest reports them as test failures.

Protocol validation is identical on every surface: the surface only decides routing,
authentication, where the wire model id is read, and how a stream is framed.

**Lean from here on (S3, user 2026-12-15).** The fake server is feature-complete: three
surfaces, protocol validation and AWS eventstream. **Add no further protocol rules or
features** unless a later work package cannot be tested without them. Tests that use it
are few and sharp: one test per behaviour or contract clause, parametrised only where the
input genuinely varies (the surface, below), with no duplicate coverage between unit and
integration tests. Every work package still keeps an end-to-end integration test against
`FakeClaudeServer` with the real SDK, because the system must work the first time it
runs.

The WP2 code (commits `d89642f`..`cbfdfe7`) and its module docstrings are the source for
this file.

## Wire facts, verified against `anthropic` 2.20.0

The full research notes are in `.scratch/research/anthropic-sdk-bedrock.md` and the
verified facts of `.scratch/g0r-provider-review.md`.

**Anthropic API client** (`AsyncAnthropic`), surface `anthropic`:
- Default base URL is `https://api.anthropic.com`. `messages.create` and `stream` send
  `POST {base_url}/v1/messages`, so with `base_url="http://127.0.0.1:<port>"` the path is
  `/v1/messages` (`/v1/messages/count_tokens` for token counting).
- API keys and auth tokens are both sent as `Authorization: Bearer <token>`; the SDK
  never sends `x-api-key`. The real API also accepts `x-api-key: <key>`, which other
  clients send, and answers missing or invalid credentials with 401
  `authentication_error`. Headers include `anthropic-version`.
- The SDK resolves credentials at construction from the environment, a profile or
  federation, and reads `ANTHROPIC_BASE_URL` and `ANTHROPIC_CUSTOM_HEADERS`; the test
  safety net below neutralises all of them.
- Streaming is SSE, exactly as on Mantle (below).

**Mantle client** (`AsyncAnthropicBedrockMantle`), surface `bedrock_mantle`:
- Default base URL is `https://bedrock-mantle.{region}.api.aws/anthropic`.
  `messages.create` and `stream` send `POST {base_url}/v1/messages`, so with
  `base_url="http://127.0.0.1:<port>/anthropic"` the path is `/anthropic/v1/messages`.
  Without the `/anthropic` prefix a signed request lands on the `anthropic` surface,
  which rejects SigV4, so a wrong base URL fails as it would against real Bedrock.
- The body is the first-party Messages body. Headers include `anthropic-version` and
  `Authorization: AWS4-HMAC-SHA256 Credential=<key>/<date>/<region>/bedrock-mantle/aws4_request, ...`
  plus `X-Amz-Date`. Bedrock API keys arrive as `Authorization: Bearer <token>` instead
  of SigV4 when `AWS_BEARER_TOKEN_BEDROCK` or `ANTHROPIC_AWS_API_KEY` is set.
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

- **Text blocks** stream their text in two `text_delta`s. Each non-empty `citations`
  entry arrives as one `citations_delta`.
- **Thinking blocks** start with `{"type":"thinking","thinking":"","signature":""}`, then
  two `thinking_delta`s and one `signature_delta`.
- **Tool use blocks** (`tool_use`, `server_tool_use`) start with `input: {}`, then two
  `input_json_delta` chunks.
- **Other block fields** are unchanged in `content_block_start`: `id`, `name`,
  `caller`, `cache_control` and unknown future fields.
- **Refusals**: `message_delta.delta` also carries `stop_details` (`{"type": "refusal",
  "category": .., "explanation": ..}`).
- Every event shape is verified by round-tripping through the real SDK.
  `stream.get_final_message()` equals the `create()` response **field for field** for
  every response builder.

**`AsyncAnthropicBedrock`** (bedrock-runtime), surface `bedrock_runtime`:
- `POST /model/{model}/invoke` with `anthropic_version` in the body, and `model` and
  `stream` removed. SigV4 service `bedrock`. Bedrock API keys arrive as
  `Authorization: Bearer <token>` instead of SigV4 when `AWS_BEARER_TOKEN_BEDROCK` is
  set.
- Streaming sends `POST /model/{model}/invoke-with-response-stream` and reads the AWS
  binary eventstream (`application/vnd.amazon.eventstream`) with the SDK's
  `AWSEventStreamDecoder`. Each frame is a prelude (total length, headers length, prelude
  CRC32), the headers `:event-type: chunk`, `:content-type: application/json` and
  `:message-type: event`, a payload `{"bytes": "<base64 of one event's JSON>"}` and a
  message CRC32. The events are the same sequence as the SSE stream above.
- The SDK does not support token counting or batches on this surface.

**Error statuses and retries.** The SDK maps 400, 401, 402, 403, 404, 408, 409, 412,
413, 422, 429, 431, 499, 500, 501, 503, 504 and 529 to typed exceptions. By default it retries 408, 409, 429, 5xx and
connection errors, honouring `retry-after-ms` (preferred) and `retry-after`, unless the
response carries `x-should-retry: false`. The harness creates its SDK clients with
`max_retries=0` and retries the same set itself (models.md), so the fake server's retry headers are
read by `ClaudeModelClient`, not by the SDK.

## Public API

Re-exported from `base_harness.testing`:

| Group | Names |
|---|---|
| Server | `FakeClaudeServer`, `Surface` |
| Journal | `RequestJournal`, `RecordedRequest`, `ParsedAuthorization`, `ServerFailure` |
| Policies | `SimulatedModelPolicy`, `ScriptedPolicy`, `RuleBasedPolicy`, `RoutedPolicy`, `respond_with`; rule helpers `last_tool_results`, `available_tool_names`, `last_user_text` |
| Responses | `text_response`, `tool_use_response`, `refusal_response`, `truncated_response`, `SimulatedToolCall`, `SimulatedUsage`, `fake_signature` |
| Errors (simulated) | `SimulatedHttpError`, `standard_http_error` |
| Streams | `encode_message_as_events`, `encode_message_as_event_frames` (SSE) |
| Protocol | `find_protocol_violations` |
| Credentials | `applied_fake_credentials` |
| Assertion errors | `FakeClaudeError`, `ScriptExhaustedError`, `UnmatchedRequestError`, `InvalidSimulationError`, `EmptyJournalError`, `ServerNotStartedError` |

**Ids are assigned by the server**, never by the builders. Each server owns one id
sequence (`msg_fake_<n>` and `toolu_fake_<n>`, counting from 1). So ids are unique and
deterministic within one server, and the same scripted dict can be sent many times
without ever repeating an id. `ResponseIdentifierSequence` is internal and **not
public**.

## Modules

**Errors, journal and records**

| File | Contract |
|---|---|
| `testing_errors.py` | `FakeClaudeError(AssertionError)` (base), `ScriptExhaustedError`, `UnmatchedRequestError`, `InvalidSimulationError`, `EmptyJournalError`, `ServerNotStartedError`. No extra state; the message tells the test author what to change. |
| `wire_json.py` | `encode_wire_json(value) -> str`: compact, ASCII-only, key order preserved; accepts read-only mappings and tuples (values from a frozen `RecordedRequest`). |
| `frozen_json.py` | `freeze_json_object(mapping) -> Mapping[str, object]`: a read-only deep copy (objects become `MappingProxyType` over fresh dicts, arrays become tuples). It shares no mutable container with the input and still compares equal to the equivalent dicts. |
| `authorization_parsing.py` | The one credential parser, shared by the journal and the authentication check. `AuthorizationScheme = Literal["AWS4-HMAC-SHA256", "Bearer", "x-api-key", "unrecognised"]`. `@dataclass(frozen=True, slots=True) class ParsedAuthorization{scheme, signed_date, signed_region, signed_service}`. The three scope fields are set only for a well-formed SigV4 credential scope (five non-empty parts ending `aws4_request`), else `None`. `parse_authorization(value) -> ParsedAuthorization \| None` (`None` for missing or blank). `parse_authentication(headers) -> ParsedAuthorization \| None` parses the **first** `Authorization` header of raw `(name, value)` pairs (names matched case-insensitively); when there is none (or it is blank), a non-blank `x-api-key` header gives `scheme="x-api-key"` with no scope fields; neither gives `None`. Anything other than exactly `AWS4-HMAC-SHA256 ...` or `Bearer <token>` is `"unrecognised"`, including a raw key and `AWS4-HMAC-SHA256,Credential=...`. **Credential material never leaves this module**: the access key id, signature, bearer token, `x-api-key` value and unrecognised values are dropped. |
| `recorded_request.py` | `@dataclass(frozen=True, slots=True) class RecordedRequest{method, path (no query), header_names: frozenset[str] (lowercased), authorization: ParsedAuthorization \| None, body: Mapping[str, object] (deep-frozen on construction), surface: Surface}` (`Surface` from `claude_surfaces`). Helpers: `authorization_scheme` (property), `model_identifier -> str \| None` (property: the **wire** model id, read from the body `model` on `anthropic` and `bedrock_mantle`, or the URL-decoded path segment on `bedrock_runtime`), `is_streaming` (property: `"stream": true` in the body, or the `invoke-with-response-stream` path), `system_text() -> str`, `tool_names() -> tuple[str, ...]`, `messages() -> tuple[Mapping, ...]`. `build_recorded_request(*, method, path, headers, body, surface)` parses the authentication with `parse_authentication`. Header values are **never stored**: an `x-api-key` is recorded only as the scheme `x-api-key`. |
| `request_journal.py` | `ServerFailureKind = Literal["protocol_violation", "script_exhausted", "simulation_error", "unexpected_exception"]`. `protocol_violation` covers refused bodies and protocol violations (answered 400, or 413 for an oversized body); the other three are answered 500. `@dataclass(frozen=True) class ServerFailure{kind, description}`. `describe_exception(error) -> str` (type, message, three innermost frames, one line). `class RequestJournal`, thread-safe and append-only: `record(request)`, `requests() -> tuple[RecordedRequest, ...]`, `last()` (raises `EmptyJournalError`), `count` (property), `record_failure(failure)`, `failures() -> tuple[ServerFailure, ...]`, `script_exhausted() -> bool`, `assert_no_failures()` (raises `FakeClaudeError` listing every failure), `clear()`. |

**Simulated responses and policies**

| File | Contract |
|---|---|
| `simulated_content.py` | `SimulatedUsage{input_tokens=25, output_tokens=10, cache_creation_input_tokens=0, cache_read_input_tokens=0}` with `as_wire_dict()`; negative counts raise `InvalidSimulationError`. `SimulatedToolCall{name, arguments, identifier=None}`: `None` lets the server assign `toolu_fake_<n>`; an explicit id is sent unchanged. `fake_signature(thinking)` (`"sig_" + sha256(thinking)[:24]`; the fake is the only signer, so its protocol check recomputes it). Block builders `text_block`, `thinking_block` and `tool_use_block` (no `id` when the call has none). Deterministic, random-free. |
| `simulated_responses.py` | Builders returning a fresh response dict **without server-assigned parts** (no message `id`, no `tool_use` ids unless a call names one, no `model` unless given): `text_response(text, *, model=None, stop_reason="end_turn", usage=None, thinking=None)`; `tool_use_response(calls, *, model=None, text=None, thinking=None, usage=None)` (`stop_reason="tool_use"`; no calls or a nameless call raises `InvalidSimulationError`); `refusal_response(*, model=None, category="cyber", explanation=...)` (empty content, `stop_details`); `truncated_response(*, model=None, partial_text, usage=None)` (`max_tokens`). `usage=None` means `SimulatedUsage()`. |
| `simulated_message_completion.py` | `ResponseIdentifierSequence` (internal; thread-safe `msg_fake_<n>` and `toolu_fake_<n>` counters). `complete_simulated_message(message, *, requested_model, identifiers) -> dict` returns a completed copy: it adds `id`, `model` (the requested one) and the `id` of every `tool_use` block lacking one. Explicit ids and models win. The copy is then checked by `validate_simulated_message`. The input is never mutated. |
| `simulated_message_validation.py` | `validate_simulated_message(message)`: **the single shape check** for simulated responses, run on every completed message before it goes out as JSON, SSE or AWS eventstream, so `create` and `stream` accept and refuse exactly the same messages on every surface. It raises `InvalidSimulationError` naming the first problem. Required: `type="message"`, `role="assistant"`, a non-empty `id`; `content` a list of objects with string `type`; string-or-null `stop_reason`/`stop_sequence`; `usage` with integer `input_tokens` and `output_tokens`. Per block: `text` has string `text` (and `citations`, when present and not null, is a list of objects); `thinking` has string `thinking` and `signature`; `redacted_thinking` has string `data`; `tool_use`/`server_tool_use` have non-empty `id` and `name` and an object `input`. `model` is not checked. |
| `simulated_errors.py` | `@dataclass(frozen=True) class SimulatedHttpError{status, error_type, message, retry_after_seconds=None}` with `response_body()` (`{"type":"error","error":{"type","message"}}`) and `response_headers()` (`retry-after` in whole seconds rounded up, and `retry-after-ms`). `standard_http_error(status, *, message=None, retry_after_seconds=None)` uses the API's error type for the status (429 → `rate_limit_error`, 529 → `overloaded_error`, …). |
| `simulated_policies.py` | `SimulatedResult = Mapping \| SimulatedHttpError`; `ResponseFactory = Callable[[RecordedRequest], SimulatedResult]`; `PolicyOrFactory`. `class SimulatedModelPolicy(Protocol)` (runtime-checkable): `respond(request) -> SimulatedResult`, called from handler threads, possibly concurrently. `respond_with(handler, request)` calls a policy or a factory. `ScriptedPolicy(responses)`: items in order, each a dict, an error, or a policy or factory (answered through `respond_with`); `remaining_count`; each item handed out once; raises `ScriptExhaustedError` past the end. `RuleBasedPolicy(rules, fallback=None)`: first matching `(predicate, handler)` wins, else `fallback`, else `UnmatchedRequestError`. `RoutedPolicy(routes, *, default=None)`: the first marker substring (mapping order) found in `request.system_text()` wins; empty markers raise `InvalidSimulationError`. |
| `request_inspection.py` | Pure rule helpers: `last_tool_results(request) -> tuple[Mapping, ...]`, `available_tool_names(request) -> tuple[str, ...]`, `last_user_text(request) -> str`. |
| `message_stream_events.py` | `message_stream_events(message) -> tuple[dict[str, object], ...]`: the stream event payloads in the event order above, independent of framing (each payload's `type` is its event name). `message_start` carries no stop fields; `stop_details` is in `message_delta` when present. The message must be complete and pass `validate_simulated_message` (else `InvalidSimulationError`). Encoding is generic over block fields: the start block is the block minus its streamed fields. Streamed fields: text (two deltas; one for a single character, none when empty), citations (one `citations_delta` each), thinking (two deltas plus a signature delta), tool input JSON (two chunks split at the middle). Other block types are sent whole. Deterministic. Internal. |
| `server_sent_events.py` | `encode_message_as_event_frames(message) -> tuple[bytes, ...]` (one SSE frame per event of `message_stream_events`: `event:` line, `data:` compact JSON line, blank line) and `encode_message_as_events(message) -> bytes` (the frames joined). How the `anthropic` and `bedrock_mantle` surfaces stream. Deterministic. |
| `aws_event_stream.py` | `encode_message_as_event_stream_frames(message) -> tuple[bytes, ...]`: one AWS eventstream `chunk` frame per event of `message_stream_events`, each event's JSON base64-encoded (the frame layout above); `encode_event_stream_frame(headers, payload) -> bytes` builds one frame. Standard library only (`struct`, `zlib.crc32`, `base64`). A header name over 255 UTF-8 bytes or a value over 65535 raises `InvalidSimulationError`. Internal (used by the exchange for `bedrock_runtime` streams); deterministic. |

**Protocol validation** (rules in the next section)

| File | Contract |
|---|---|
| `messages_protocol_validation.py` | `find_protocol_violations(body: Mapping[str, object]) -> tuple[str, ...]`: one readable message per violation, `()` when valid. It applies to every `messages`, `count_tokens` and `invoke` body, on every surface. It checks that `messages` is a list of message objects (non-objects are reported and skipped). Then it combines the five rule modules below, in this stable order: parameters, cache markers, structure, content, tool pairing. Pure; never raises on odd shapes. |
| `request_parameter_validation.py` | `find_parameter_violations(body) -> list[str]`. `declared_tool_names(body) -> frozenset[str]`, **empty** when `tools` is absent or empty, so the undeclared-tool rule always runs. |
| `cache_marker_validation.py` | `find_cache_marker_violations(body) -> list[str]`. It collects non-null `cache_control` markers in prompt order: tools, `system` blocks, message blocks (a `tool_result`'s own marker, then markers nested in its `content`), then a top-level `cache_control`. |
| `message_structure_validation.py` | `find_structure_violations(messages) -> list[str]`: the role sequence. |
| `content_block_validation.py` | `find_content_violations(messages) -> list[str]`: per-message content. Blocks nested in `tool_result` content are not checked. |
| `conversation_turns.py` | `json_sequence(value)` and `json_objects(value)` read plain or frozen JSON arrays. `message_content_blocks(message) -> tuple[Mapping, ...]` turns string content into one text block (none when empty). `ConversationTurn{role, first_index, last_index, blocks}` has `location` (`messages[3]` or `messages[3..4]`) and `blocks_of_type(type)`. `merge_into_turns(messages)` merges consecutive same-role messages into one turn, as the real API does. |
| `tool_pairing_validation.py` | `find_tool_pairing_violations(turns, declared_tool_names) -> list[str]`, over merged turns. Messages name the turn location and the offending id (a missing id reads `None`). |

**HTTP**

| File | Contract |
|---|---|
| `claude_surfaces.py` | `Surface = Literal["anthropic", "bedrock_mantle", "bedrock_runtime"]` and `SURFACES` (every surface, in that order, for parametrised tests). `base_path_for(surface) -> str`: the path a client's base URL ends with (`""` for `anthropic` and `bedrock_runtime`, `"/anthropic"` for `bedrock_mantle`; an unknown surface raises `InvalidSimulationError`). `split_runtime_path(path) -> RuntimePath \| None`: `/model/{model}/{operation}` split into the URL-decoded model id and the operation, `None` for another shape. The path constants shared by routing and recording live here. A request's surface depends on its path only, never on its authentication. |
| `request_routing.py` | `FakeRoute{surface, operation}` where `operation` is `messages` (create a message, as JSON or as a stream) or `count_tokens`; `RouteRejection{status, error_type, message}`; `resolve_route(method, path) -> FakeRoute \| RouteRejection`. The surface is decided **by the path only**: `POST /v1/messages` and `POST /v1/messages/count_tokens` → `anthropic`; `POST /anthropic/v1/messages` and `POST /anthropic/v1/messages/count_tokens` → `bedrock_mantle`; `POST /model/{model}/invoke` and `POST /model/{model}/invoke-with-response-stream` → `bedrock_runtime` `messages` (whether it streams is `RecordedRequest.is_streaming`). Anything else (including non-POST) → 404 `not_found_error` listing the routes. |
| `request_body_parsing.py` | `@dataclass(frozen=True, slots=True) class BodyRejection{status, error_type, message}`. `parse_request_body(raw_body, *, unread_length: int \| None = None) -> Mapping[str, object] \| BodyRejection`; `unread_length` is the declared length of a body the transport refused to read. A body over `MAXIMUM_BODY_BYTES` (32,000,000, read or declared) gets 413 `request_too_large`. These get 400 `invalid_request_error`: invalid UTF-8 (including UTF-16), invalid JSON including `NaN`/`Infinity`, nesting deeper than `MAXIMUM_NESTING_DEPTH` (64, a fake limit; checked iteratively), or a non-object top level. Never raises. |
| `request_authorization.py` | `@dataclass(frozen=True, slots=True) class AuthorizationRejection{status, error_type, message}`. `authorization_rejection(authorization: ParsedAuthorization \| None, *, surface, region) -> AuthorizationRejection \| None` takes the result of `parse_authentication`. `anthropic` answers like the Anthropic API, 401 `authentication_error`: it accepts `Bearer <token>` (how the SDK sends API keys and auth tokens) and `x-api-key`, and refuses no credentials, SigV4 and unrecognised schemes. `bedrock_mantle` and `bedrock_runtime` answer like Bedrock, 403 `permission_error`: they accept `Bearer <token>` (Bedrock API keys) and SigV4 when the credential scope is well formed, its region equals `region`, and its service is `bedrock-mantle` or `bedrock` respectively; they refuse no credentials, `x-api-key` (where the real service is unclear, the fake is stricter) and unrecognised schemes. Messages are built from the parsed fields only, so they never echo a key, signature, token or raw value. The signature is not verified. |
| `http_replies.py` | `OutgoingHttpReply{status, headers, body_chunks, chunked}` with `with_header`; `json_reply`, `error_reply`, `event_stream_reply(frames)` (chunked `text/event-stream`), `aws_event_stream_reply(frames)` (chunked `application/vnd.amazon.eventstream`). `StreamFormat = Literal["server_sent_events", "aws_event_stream"]`. `reply_for_simulated_result(result, *, requested_model, stream_format: StreamFormat \| None, identifiers)`: an error becomes its status, body and retry headers. A response mapping is completed and validated **once**, then sent as JSON (`None`), SSE or AWS eventstream, so every path sends the same message. Anything else raises `InvalidSimulationError`. Header names lowercase. |
| `http_exchange.py` | `IncomingHttpRequest{method, target (path and query), headers (raw pairs), body, unread_body_length: int \| None = None}` (the last is the declared length of a body the transport refused to read). `FakeClaudeExchange(policy, journal, *, require_signed_requests, validate_protocol, region)` owns the server's single `ResponseIdentifierSequence`. `handle(request) -> OutgoingHttpReply` never raises and is thread-safe. Steps below the tables. |
| `http_request_handler.py` | `FakeClaudeRequestHandler` serves one HTTP/1.1 keep-alive connection. It waits for request bytes by polling every 0.05 s and ends the connection when the client closes, the server is closing, or after 30 s idle. Polling is what lets `stop()` end idle connections on every platform. It reads the `Content-Length` body (none means an empty body, then close); a declared length above `MAXIMUM_BODY_BYTES` is never read (the request carries `unread_body_length`, the exchange answers 413, and the connection closes after the reply). It writes either one body with `content-length`, or a chunked reply with one flushed chunk per stream frame (SSE or AWS eventstream). A client disconnecting mid-reply closes only its own connection; pipelined requests are served. Access logs go to `logging` at debug level. |
| `http_transport.py` | `FakeClaudeHttpServer(exchange)`: `ThreadingHTTPServer` on `127.0.0.1:0`, backlog 128, one daemon thread per connection, **every connection tracked**. `is_closing() -> bool`. `close_connections(timeout_seconds)` marks the server as closing, shuts down every open connection (`SHUT_RDWR`) and joins the handler threads within the bound. Subclassing the stdlib server classes is the only inheritance besides the errors. |

**Server and environment**

| File | Contract |
|---|---|
| `fake_claude_server.py` | `class FakeClaudeServer(policy: SimulatedModelPolicy, *, require_signed_requests: bool = True, validate_protocol: bool = True, region: str = "us-east-1")`. One server serves all three surfaces at once (`region` is the SigV4 region the Bedrock surfaces accept). `start()` (at most once) binds `127.0.0.1:0` and serves from a daemon thread. `stop()` is idempotent: it stops accepting, closes the listening socket (new connects are **refused**) and closes every kept-alive connection, so a pooled SDK connection fails instead of being served and no handler thread outlives it. Use it with `with` or `async with` (the async exit stops in a worker thread). `is_serving() -> bool` (a method). `base_url_for(surface: Surface) -> str`: `http://127.0.0.1:<port>` for `anthropic` and `bedrock_runtime`, `http://127.0.0.1:<port>/anthropic` for `bedrock_mantle`; tests build the typed provider settings with it in one line (there is no raw provider configuration helper). Properties: `port`, `region` and `journal`. Reading an address before `start()` raises `ServerNotStartedError`; a second `start()` or an empty region raises `InvalidSimulationError`. |
| `environment.py` | `@contextmanager applied_fake_credentials(*, anthropic_config_directory: Path \| None = None)`, the only credential helper. It sets dummy credentials for every provider and blocks every path to a real one (the exact variable names are verified against the installed SDK source):<br>- sets `AWS_ACCESS_KEY_ID=fake-access-key`, `AWS_SECRET_ACCESS_KEY=fake-secret-key`, `AWS_REGION=us-east-1` and a dummy `ANTHROPIC_API_KEY`;<br>- sets the tripwire base URLs `ANTHROPIC_BASE_URL`, `ANTHROPIC_BEDROCK_MANTLE_BASE_URL` and `ANTHROPIC_BEDROCK_BASE_URL` to `http://127.0.0.1:9` (a closed port), so a client built without an explicit `base_url` fails instead of reaching a real host;<br>- neutralises **every credential-chain variable botocore and the `anthropic` SDK read**, verified in their source (`botocore/credentials.py`, `botocore/configprovider.py`, `anthropic/lib/credentials/`, `anthropic/lib/bedrock/`). The known names: it removes `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_PROFILE`, `ANTHROPIC_CUSTOM_HEADERS`, the federation variables `ANTHROPIC_IDENTITY_TOKEN`, `ANTHROPIC_IDENTITY_TOKEN_FILE`, `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_WORKSPACE_ID` and `ANTHROPIC_SCOPE`, the Bedrock bearer keys `ANTHROPIC_AWS_API_KEY` and every `AWS_BEARER_TOKEN_*` variable (`AWS_BEARER_TOKEN_BEDROCK` included), the profile variables `AWS_PROFILE` and `AWS_DEFAULT_PROFILE`, `AWS_SESSION_TOKEN`, `AWS_SECURITY_TOKEN`, `AWS_CREDENTIAL_EXPIRATION` and `AWS_ACCOUNT_ID`, the web-identity and role (STS) variables `AWS_WEB_IDENTITY_TOKEN_FILE`, `AWS_ROLE_ARN` and `AWS_ROLE_SESSION_NAME`, the container-provider variables `AWS_CONTAINER_CREDENTIALS_RELATIVE_URI`, `AWS_CONTAINER_CREDENTIALS_FULL_URI`, `AWS_CONTAINER_AUTHORIZATION_TOKEN` and `AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE`, and the legacy `AWS_CREDENTIAL_FILE` (removed, not pointed at a missing path: botocore raises `ConfigNotFound` for a missing one instead of skipping it);<br>- points `AWS_CONFIG_FILE`, `AWS_SHARED_CREDENTIALS_FILE` and `BOTO_CONFIG` at nonexistent paths and sets `AWS_EC2_METADATA_DISABLED=true`;<br>- with `anthropic_config_directory`, sets `ANTHROPIC_CONFIG_DIR` to it (the test fixture passes an empty temporary directory, so no `ant auth login` profile is ever used; `demo` does not pass it).<br>It restores every touched variable on exit (also on error), keeps the previous values only to restore them and never logs them, and is not thread-safe (`os.environ` is global). |
| `__init__.py` | Re-exports the public API above. |

**`FakeClaudeExchange.handle`**, in order:
1. Route the request, which decides its surface. Unknown routes get a 404 error body.
2. Parse the body with `parse_request_body`. A refused body gets its 413 or 400, is
   flagged as a `protocol_violation` failure and is **not recorded**. A JSON object is
   recorded as a `RecordedRequest` (also when it is refused in the next steps).
3. When `require_signed_requests`, refuse authentication that the surface does not
   accept with the `AuthorizationRejection`: 401 `authentication_error` on `anthropic`,
   403 `permission_error` on the Bedrock surfaces.
4. When `validate_protocol`, run `find_protocol_violations(body)` on every body, on
   every surface. Any violation gives 400 `invalid_request_error`
   whose message lists the violations **one per line** (`"\n"`), plus a journal
   `ServerFailure(kind="protocol_violation")`. The policy is not consulted, so no
   scripted response is consumed.
5. `count_tokens` answers `{"input_tokens": max(1, body_bytes // 4)}`.
6. Otherwise ask the policy. Its answer is completed (ids from the server's sequence,
   the requested wire `model` when absent) and validated, then sent as JSON, as SSE for
   streaming `anthropic` and `bedrock_mantle` calls, or as AWS eventstream for
   `invoke-with-response-stream`.

Every reply carries `request-id: req_fake_<n>` (counting from 1). Any exception while
answering becomes a journal `ServerFailure` and a 500 `api_error` with a short
traceback summary. Every flagged reply (refused body, protocol 400, fake-originated
500) carries `x-should-retry: false`.

## Protocol rules (R-F04)

`find_protocol_violations` reports what the real API would reject. Where the real API
is unclear, the fake is stricter. **Consecutive same-role messages are legal** (the API
merges them), so the tool-pairing rules apply to merged turns (`conversation_turns`).

**Parameters** (`request_parameter_validation`):
1. `temperature`, `top_p` or `top_k` present.
2. `tool_choice.type` of `any` or `tool` (forced tool choice).
3. `thinking` that is not an object with `type: "adaptive"`. The real API rejects
   `"enabled"`; the fake also rejects `"disabled"` (omit `thinking` instead).
4. A tool definition name not matching `^[a-zA-Z0-9_-]{1,64}$`, or repeating an earlier
   tool's name.

**Cache markers** (`cache_marker_validation`):

5. More than 4 non-null `cache_control` markers in total: tools, system blocks, message
   blocks (including blocks nested in `tool_result` content), and 1 for a top-level
   `cache_control`.
6. A `ttl: "1h"` marker after a 5-minute one (a marker without `ttl` counts as `"5m"`),
   reported once.

**Structure** (`message_structure_validation`):

7. `messages` is not a non-empty list of message objects. `messages[0]` is not a user
   message; a leading `system` message is reported separately, because the system
   prompt belongs in the top-level `system` field.
8. A role other than `user`, `assistant` or `system`.
9. A mid-conversation `system` message that does not come right after a `user` message,
   or that is followed by anything but an `assistant` message (it may be last).
10. **No prefill**: the last message must not be an `assistant` message. The
    conversation ends with a `user` message or a correctly placed `system` message.

**Content** (`content_block_validation`):

11. Empty content (missing, `""` or `[]`) in any message. Content that is neither a
    string nor a list, or a list entry that is not an object.
12. Text (string content or a `text` block) without non-whitespace characters.
13. A `text` block with non-empty `citations` in a `user` message. A `document` or
    `image` block outside a `user` message.
14. An assistant `thinking` block without a string `thinking` or without a non-empty
    string `signature`. A `sig_` signature (from the fake, the only signer) that differs
    from `fake_signature(thinking)`, so an edited block is caught. A `redacted_thinking`
    block without non-empty string `data`.

**Tool pairing** (`tool_pairing_validation`, merged turns):

15. A `tool_use` id of an assistant turn without a matching `tool_result` in the
    immediately following turn, which must be a user turn.
16. A `tool_result` whose id is not a `tool_use` id of the immediately preceding
    assistant turn, or a second `tool_result` for the same id in one user turn.
17. Any other block before a `tool_result` block in a user turn.
18. Duplicate `tool_use` ids anywhere in the history.
19. A `tool_use` naming a tool that the request does not declare. **This always runs**:
    with no `tools` declared, every `tool_use` in the history is reported.

## The test safety net (repo root `conftest.py`)

No test may reach a real host or use a real credential, on any provider.
- The repo-root `conftest.py` covers `tests/`, `graphs/tests` and `evals/tests`. In
  normal mode it holds an **autouse, session-scoped** fixture that applies
  `applied_fake_credentials(anthropic_config_directory=<an empty temporary directory>)`
  for the whole session. Subprocess end-to-end tests inherit that environment.
- Missing-credential behaviour is tested at unit level, or through the Bedrock
  provider's preflight with its own fresh `boto3.Session` (providers.md). No test relies
  on the SDK's process-cached boto3 session.
- **Live tests** run in their own pytest process,
  `BASE_HARNESS_LIVE_TESTS=1 uv run python -m pytest -m live`, and only with the user's
  approval. The root `conftest.py` reads `BASE_HARNESS_LIVE_TESTS` in
  `pytest_configure`, before any fixture runs:
  - not `1` (normal mode): every `live` test is skipped and the safety net applies to
    the session;
  - `1` (live mode): every test without the `live` marker is deselected and the safety
    net is **not** applied, so the process holds no fake-credential SDK client and no
    boto3 session cached from dummy keys.

  A live test loads its real provider settings from an explicit provider config file
  with verified prices (`load_settings`, never the environment), and a
  `ModelAuthenticationError` on open skips the test: the provider's own preflight is the
  credential check. Every live test runs under a run budget (`HarnessRuntimeSettings.run_budget`,
  or the `RunBudgetSettings` of its own `RunBudgetLedger`) with `max_model_calls` and
  `max_estimated_cost` set, so it cannot run without prices (a cost cap without prices
  fails fast with `ConfigurationError`).

## Tests

In `tests/unit/testing/` and `tests/integration/testing/` (files named
`test_fake_claude_*`), with the **real** `AsyncAnthropic`, `AsyncAnthropicBedrockMantle`
and `AsyncAnthropicBedrock` clients against the server. Only what depends on the
surface is parametrised over the three surfaces: routing, authentication acceptance and
rejection, wire model-id extraction, one `create` and one `stream` round trip, and
error statuses. Everything after routing is surface-independent and tested once:
- `create` and `stream` with text, citations, thinking (signature preserved) and tool
  use; several tool uses in one response; refusal `stop_details` through SSE and
  through AWS eventstream;
- **stream equals create**: `stream.get_final_message()` equals the `create()` response
  field for field, for every response builder (SSE), and once on `bedrock_runtime`
  (AWS eventstream);
- repeated identical tool calls get fresh server-assigned ids, so the agent's history
  passes the duplicate-id rule;
- error statuses mapping to SDK exceptions; retry headers; `x-should-retry: false`;
- the journal capturing bodies, surfaces and failures; unauthenticated, unrecognised and
  wrongly scoped requests rejected; SigV4 rejected on `anthropic`; bearer tokens
  accepted; `x-api-key` accepted on `anthropic`, rejected on both Bedrock surfaces, and
  recorded only as its scheme; a request with no credential header rejected (401 on
  `anthropic`, 403 on Bedrock); no credential material in the journal (including a
  scheme-less raw key); the first `Authorization` header is the one recorded and
  checked; script exhaustion reported;
  concurrent requests;
- body parsing: 413 above 32,000,000 bytes; 400 for non-UTF-8, `NaN` and over-deep
  nesting, flagged and unrecorded;
- `find_protocol_violations`: one known-bad body per rule, with exact messages. These
  include a trailing assistant message (prefill), misplaced `system` messages, a
  `tool_use` with no tools declared, duplicate `tool_result`s, stale thinking
  signatures, and markers nested in `tool_result` content. Known-good bodies include a
  full tool loop, merged same-role messages and thinking blocks with real fake
  signatures;
- the server answering 400 with violations one per line and journaling a
  `protocol_violation` without consuming the script; `validate_protocol=False` turning
  the check off;
- `applied_fake_credentials`: every variable set, removed and restored (including
  `AWS_DEFAULT_PROFILE`, the container and web-identity variables, `AWS_CREDENTIAL_FILE`,
  an `AWS_BEARER_TOKEN_*` variable and `BOTO_CONFIG`);
  the tripwire base URLs refuse a client built without `base_url`;
- the root `conftest.py` modes: normal mode skips `live` tests and applies the net; live
  mode deselects every other test and does not apply it;
- lifecycle: after `stop()` a pooled keep-alive connection fails, a connect to the old
  port is refused, and no handler thread is left running.
