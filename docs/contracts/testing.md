# Contract: `testing/`, the fake Claude server (WP-L5)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

**Purpose:** run the **real** SDK clients end to end, offline, against a local HTTP
server:
- it scripts the model's replies;
- it records what crossed the wire;
- it rejects the protocol mistakes our agent loop could make.

It is test tooling: the library never imports it.

Imports: the standard library (`http.server`, `threading`, `json`, `uuid`, `zlib`) only.
It never imports `base_harness` packages other than `testing` itself.

## Surfaces

### `claude_surfaces.py` (~, target 80 lines)
```python
class ClaudeSurface(StrEnum):
    ANTHROPIC = "anthropic"
    BEDROCK_MANTLE = "bedrock_mantle"
    BEDROCK_RUNTIME = "bedrock_runtime"

@dataclass(frozen=True, slots=True)
class RoutedRequest:
    surface: ClaudeSurface
    path_model_identifier: str | None   # bedrock-runtime only (URL-decoded from the path)
    runtime_streaming: bool             # True for invoke-with-response-stream

def route_request(path: str) -> RoutedRequest | None   # POST paths only
def base_url_for(surface: ClaudeSurface, port: int) -> str
```
| Path | Surface | `base_url_for` |
|---|---|---|
| `/v1/messages` | ANTHROPIC | `http://127.0.0.1:<port>` |
| `/anthropic/v1/messages` | BEDROCK_MANTLE | `http://127.0.0.1:<port>/anthropic` |
| `/model/{id}/invoke` | BEDROCK_RUNTIME, `runtime_streaming=False` | `http://127.0.0.1:<port>` |
| `/model/{id}/invoke-with-response-stream` | BEDROCK_RUNTIME, `runtime_streaming=True` | (same) |

Any other path gives `None`.

## Requests and journal

### `recorded_request.py` (~, target 110 lines)
`@dataclass(frozen=True, slots=True) class RecordedRequest`, with fields:
- `surface: ClaudeSurface`;
- `path: str`;
- `headers: Mapping[str, str]`, with lower-cased names;
- `body: Mapping[str, object]`, the parsed JSON;
- `streaming: bool`. This is `body.get("stream") is True` on ANTHROPIC and MANTLE, and
  `runtime_streaming` on RUNTIME.

Read-only properties (the request-inspection helpers move here):
- `model_identifier`: `body["model"]`, or the path model id on RUNTIME;
- `messages: tuple[Mapping, ...]`;
- `system_text: str`, the joined text of a string or block-list `system`;
- `tool_names: tuple[str, ...]`, the declared tools;
- `last_user_text: str`, the text blocks of the last user message;
- `last_tool_results: tuple[Mapping, ...]`, the tool_result blocks of the last user
  message.

### `request_journal.py` (~, target 70 lines)
`RequestJournal`, thread-safe with one lock:
- `record_request(request)`, `record_failure(description: str)`;
- `requests -> tuple[RecordedRequest, ...]`, `failures -> tuple[str, ...]`;
- `assert_no_failures()` raises `AssertionError` listing the failures;
- `clear()`.

## Scripted replies

### `simulated_responses.py` (~, target 150 lines)
```python
@dataclass(frozen=True, slots=True)
class SimulatedResponse:
    content: tuple[Mapping[str, object], ...]
    stop_reason: str
    usage: Mapping[str, int]

def text_reply(text: str, *, usage: Mapping[str, int] | None = None) -> SimulatedResponse
def tool_use_reply(tool_name: str, arguments: Mapping[str, object], *, text: str | None = None, usage=None) -> SimulatedResponse
def multi_tool_use_reply(calls: Sequence[tuple[str, Mapping[str, object]]], *, usage=None) -> SimulatedResponse
def emit_output_reply(arguments: Mapping[str, object], *, usage=None) -> SimulatedResponse   # tool_use_reply("emit_output", ...)
def refusal_reply(*, usage=None) -> SimulatedResponse          # empty content, stop_reason "refusal"
def max_tokens_reply(text: str, *, usage=None) -> SimulatedResponse   # stop_reason "max_tokens"
def complete_message(response: SimulatedResponse, *, model: str) -> dict[str, object]
```
- A `tool_use` id is `"toolu_" + uuid4().hex`, fixed when the reply is built. So each
  reply object is sent once: a script never reuses one reply object (`[reply] * 2`
  would repeat an id, which rule 5 rejects).
- The default usage is `{"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}`.
- `stop_reason` is `"tool_use"` when a `tool_use` block exists, otherwise `"end_turn"`,
  except for the explicit replies above.
- `complete_message` returns:
  ```python
  {"id": "msg_" + uuid4().hex, "type": "message", "role": "assistant", "model": model,
   "content": [...], "stop_reason": ..., "stop_sequence": None, "usage": {...}}
  ```

### `simulated_errors.py` (~, target 80 lines)
- `@dataclass(frozen=True, slots=True) class SimulatedError{status: int, error_type: str, message: str, headers: Mapping[str, str]}`.
- Builders:

  | Builder | `status`, `error_type` |
  |---|---|
  | `rate_limited()` | 429, `rate_limit_error`, with header `retry-after-ms: 1` (the SDK honours it, so a retry is fast; it ignores `retry-after: 0`) |
  | `overloaded()` | 529, `overloaded_error` |
  | `authentication_failed()` | 401, `authentication_error` |
  | `invalid_request(message)` | 400, `invalid_request_error` |
  | `not_found()` | 404, `not_found_error` |

- `error_body(error) -> dict` returns
  `{"type": "error", "error": {"type": ..., "message": ...}}`.

### `simulated_policies.py` (~, target 110 lines)
- `type SimulatedReply = SimulatedResponse | SimulatedError`.
- `class SimulatedModelPolicy(Protocol): def respond(self, request: RecordedRequest) -> SimulatedReply`.
- `ScriptedPolicy(replies: Sequence[SimulatedReply])` gives one reply per request, in
  order. When the script is exhausted it raises `AssertionError("script exhausted")`.
- `RulePolicy(rules: Sequence[tuple[Callable[[RecordedRequest], bool], Callable[[RecordedRequest], SimulatedReply]]])`
  uses the first matching rule. No match raises `AssertionError`.
- `RoutedPolicy(routes: Mapping[str, SimulatedModelPolicy])` delegates to the first route
  whose key is a substring of `request.system_text`. No match raises `AssertionError`.

## Protocol rules (only the ones that catch our bugs)

### `message_validation.py` (+, target 130 lines)
`message_violations(body: Mapping[str, object]) -> tuple[str, ...]` returns one sentence
per broken rule:
1. `messages` is a non-empty list, and the first and the last message have role `user`.
2. Roles alternate `user`/`assistant`.
3. Every message has non-empty content, and no text block has empty text.
4. Every `tool_use` id in an assistant message is answered by exactly one `tool_result`
   in the next message. Those `tool_result` blocks come first in that message, and every
   `tool_result` answers a `tool_use` of the message immediately before it.
5. `tool_use` ids are unique across the conversation.

Each validator reports the first offence per rule. The empty-text rule also covers text
blocks nested in a `tool_result`.

### `request_validation.py` (+, target 140 lines)
`request_violations(body) -> tuple[str, ...]`:
1. `model` is a non-empty string, and `max_tokens` is a positive int.
2. Every `tool_use` name in the history is declared in `tools`, and every declared name
   matches `^[a-zA-Z0-9_-]{1,64}$`.
3. `tool_choice`, if present, has `type` `"auto"` or `"none"` (forced choice is
   rejected).
4. There are at most 4 `cache_control` markers in total: top-level, system blocks, tools
   and top-level message content blocks.
5. `thinking`, if present, equals `{"type": "adaptive"}`. `temperature`, `top_p` and
   `top_k` are absent.

## Encoding

### `stream_encoding.py` (+, target 120 lines)
- `stream_events(message: Mapping) -> tuple[dict, ...]` gives the Messages stream events
  in order: `message_start` (empty content, input usage), then per block a
  `content_block_start`, one delta and a `content_block_stop`, then `message_delta`
  (stop reason, output usage) and `message_stop`. The delta is:
  - `text_delta` for text;
  - `input_json_delta` with `json.dumps(input)` for tool_use;
  - `thinking_delta` then `signature_delta` for thinking.
- `message_start` carries `stop_reason: None` and `output_tokens: 0`, the shape the SDK
  expects. Any other block type raises `InvalidSimulationError`.
- `server_sent_events(message) -> bytes` gives each event as
  `"event: <type>\ndata: <compact json>\n\n"`.

### `aws_event_stream.py` (=, imports change only)
- `message_stream_events(message)` becomes `stream_events(message)`, from
  `stream_encoding`.
- Each `encode_wire_json(value)` becomes `json.dumps(value, separators=(",", ":"))`. The
  existing `.encode(...)` calls stay.
- It still raises `InvalidSimulationError` from `testing_errors`. Nothing else changes.

## Server

### `request_handler.py` (+, target 195 lines: one guarded flow, written out step by step)
```python
class FakeClaudeHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, policy: SimulatedModelPolicy, journal: RequestJournal, *, validate_protocol: bool) -> None
        # super().__init__(("127.0.0.1", 0), FakeClaudeRequestHandler), then stores the three values
        # as the public attributes policy, journal and validate_protocol.
```
`class FakeClaudeRequestHandler(BaseHTTPRequestHandler)` with
`protocol_version = "HTTP/1.1"`.
- It reads `policy`, `journal` and `validate_protocol` through
  `cast(FakeClaudeHttpServer, self.server)`.
- `log_message` is silenced.

`do_POST` does these steps in order:
1. It reads exactly `Content-Length` bytes first, so the connection stays usable
   whatever happens next.
2. `route_request(self.path)`. `None` gives 404 and a journal failure.
3. Invalid JSON, or a body that is not an object, gives 400 `invalid_request_error` and
   a journal failure.
4. It builds the `RecordedRequest` and calls `journal.record_request`.
5. Everything from here on runs inside one `try`. Any exception, whether in validation,
   in `policy.respond`, or while building the answer, gives 500 with the header
   `x-should-retry: false` (the SDK never retries a test bug), and a journal failure
   with the exception text. Inside the `try`:
   1. If `validate_protocol` is set, it computes
      `message_violations(body) + request_violations({**body, "model": request.model_identifier})`.
      The bedrock-runtime body carries no `model`, so the path id fills it in; on the
      other surfaces this changes nothing. A non-empty result gives 400
      `invalid_request_error` with the violations joined by `"; "`, and a journal
      failure. The policy is not asked.
   2. It calls `policy.respond(request)`.
   3. It builds the full answer bytes:
      - a `SimulatedError` is answered with its status, its headers and `error_body`;
      - a `SimulatedResponse` is first turned into a message with
        `complete_message(reply, model=request.model_identifier)`, then encoded:
        - streaming on ANTHROPIC or MANTLE: `text/event-stream` with `server_sent_events`;
        - streaming on RUNTIME: `application/vnd.amazon.eventstream` with the
          event-stream frames;
        - otherwise: `application/json` with the message.
6. It writes the answer. Every response sets `Content-Length` and writes the full body
   at once.

### `fake_claude_server.py` (R, target 90 lines)
```python
class FakeClaudeServer:
    def __init__(self, policy: SimulatedModelPolicy, *, validate_protocol: bool = True) -> None
    def __enter__(self) -> Self   # ThreadingHTTPServer(("127.0.0.1", 0), FakeClaudeRequestHandler) on a daemon thread
    def __exit__(self, *exception_details: object) -> None   # shutdown() then server_close()
    @property
    def journal(self) -> RequestJournal
    @property
    def port(self) -> int
    def base_url_for(self, surface: ClaudeSurface) -> str
```
- `__init__` creates the `RequestJournal` and stores the policy and the flag.
- `__enter__` builds `FakeClaudeHttpServer(policy, journal, validate_protocol=...)`, then
  starts `serve_forever(poll_interval=0.05)` on a daemon `threading.Thread`, so each
  exit takes about 50 ms.
- `__exit__` calls `shutdown()`, then `server_close()`, then joins the thread.
- `port` is `server_address[1]`, and `base_url_for` delegates to
  `claude_surfaces.base_url_for`.
- Handler threads are daemon threads. One may still serve an open keep-alive connection
  briefly after `__exit__`; joining them could deadlock, so it is documented, not handled.
- No other checks: for example, reading `port` before `__enter__` fails with the raw
  `AttributeError`.
- `validate_protocol=False` exists only for testing the validators' own failure paths.

### Unchanged and trimmed
- `environment.py` is unchanged (`applied_fake_credentials`, the safety net).
- `testing_errors.py` (~) keeps exactly `FakeClaudeError` and `InvalidSimulationError`.
  The policies raise plain `AssertionError`.

### `__init__.py` (R)
Re-export: `FakeClaudeServer`, `ClaudeSurface`, `RecordedRequest`, `RequestJournal`,
`SimulatedModelPolicy`, `SimulatedReply`, `ScriptedPolicy`, `RulePolicy`,
`RoutedPolicy`, `SimulatedResponse`, `SimulatedError`, `text_reply`, `tool_use_reply`,
`multi_tool_use_reply`, `emit_output_reply`, `refusal_reply`, `max_tokens_reply`,
`rate_limited`, `overloaded`, `authentication_failed`, `invalid_request`, `not_found`
and `applied_fake_credentials`.

**Delete:**
- `authorization_parsing.py`, `request_authorization.py`;
- `simulated_message_validation.py`, `frozen_json.py`, `wire_json.py`;
- `http_exchange.py`, `http_replies.py`, `http_transport.py`, `http_request_handler.py`;
- `request_body_parsing.py`, `request_routing.py`;
- `content_block_validation.py`, `message_structure_validation.py`,
  `tool_pairing_validation.py`, `cache_marker_validation.py`,
  `request_parameter_validation.py`, `messages_protocol_validation.py`,
  `conversation_turns.py`;
- `simulated_content.py`, `simulated_message_completion.py`;
- `message_stream_events.py`, `server_sent_events.py`, `request_inspection.py`.

## Tests

Delete every file in `tests/unit/testing/` and `tests/integration/testing/` except:
- `test_fake_claude_aws_event_stream.py`;
- `test_fake_claude_environment.py`;
- `test_fake_claude_credential_tripwire.py`;
- `test_fake_claude_safety_net_processes.py`.
Also keep `tests/integration/testing/conftest.py` (the `client_for` fixture that builds the
real SDK client for each surface). Adapt the kept files to the new API, and change nothing
else in them:
- In general:
  - `Surface` becomes `ClaudeSurface`, and string surface literals become enum members;
  - `SURFACES` becomes `tuple(ClaudeSurface)`;
  - `async with FakeClaudeServer(...)` becomes `with FakeClaudeServer(...)`;
  - `text_response` becomes `text_reply`, `tool_use_response` becomes `tool_use_reply`,
    `journal.requests()` becomes `journal.requests`, and `record.is_streaming` becomes
    `record.streaming`;
  - an authorization check reads `record.headers["authorization"]`: the scheme is
    `.split(" ", 1)[0]`, and SigV4 starts with `AWS4-HMAC-SHA256`. The parsed-authorization
    object and the `signed_service` case data are gone; the surface already tells
    mantle from runtime.
- `test_fake_claude_aws_event_stream.py`:
  - it builds its messages with `tool_use_reply` / `text_reply` and `complete_message`;
  - it imports `encode_message_as_event_stream_frames` and `encode_event_stream_frame`
    from `base_harness.testing.aws_event_stream`, and `InvalidSimulationError` from
    `base_harness.testing.testing_errors`;
  - an assertion that relied on deterministic response ids compares against the
    `complete_message` output it built instead.
- `tests/integration/providers/test_providers_fake_server_round_trip.py` (outside this
  package; the only other importer): only its testing-API calls change, as listed above.
  Its provider assertions stay as they are (WP-L3b owns them).

Then write:

| File | Tests |
|---|---|
| `unit/testing/test_fake_claude_message_validation.py` | 1 parametrised test: a valid body, plus one invalid body per rule 1–5. |
| `unit/testing/test_fake_claude_request_validation.py` | 1 parametrised test: a valid body, plus one invalid body per rule 1–5. |
| `unit/testing/test_fake_claude_stream_encoding.py` | 1: the event order for a hand-built thinking block, a text block and a tool_use block. |
| `unit/testing/test_fake_claude_policies.py` | 3: scripted order and exhaustion; rule matching; routing by system marker. |
| `integration/testing/test_fake_claude_surfaces.py` | 2, each parametrised over the 3 surfaces: the real SDK `messages.create` round trip; the real SDK `messages.stream(...).get_final_message()` equals the reply. |
| `integration/testing/test_fake_claude_errors.py` | 2: each `SimulatedError` builder raises the matching SDK exception (parametrised); a protocol violation raises `anthropic.BadRequestError` and is in the journal failures, with `ScriptedPolicy([])` so the policy is provably never asked. |
