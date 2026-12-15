"""Offline test support: a fake Claude service driven by simulated model policies.

Contract
--------
``base_harness.testing`` lets any project test Claude code without a network or real
credentials, whichever provider serves Claude. It replaces only the model service, on
three surfaces at once: the Anthropic API (``AsyncAnthropic``), Bedrock Mantle
(``AsyncAnthropicBedrockMantle``) and bedrock-runtime (``AsyncAnthropicBedrock``, JSON and
AWS eventstream). Tests use the real ``anthropic`` SDK clients, real authentication
with fake credentials, and real HTTP.

Typical use::

    policy = ScriptedPolicy([text_response("Hello!")])
    with applied_fake_credentials():
        async with FakeClaudeServer(policy) as server:
            client = AsyncAnthropic(base_url=server.base_url_for("anthropic"))
            ...
            assert server.journal.last().model_identifier == "..."

Public names (re-exported here; see each module's docstring for details):
- server: ``FakeClaudeServer``, ``Surface``;
- journal: ``RequestJournal``, ``RecordedRequest``, ``ParsedAuthorization`` (the
  credential-free summary of a request's ``Authorization`` header), ``ServerFailure``;
- policies: ``SimulatedModelPolicy``, ``ScriptedPolicy``, ``RuleBasedPolicy``,
  ``RoutedPolicy``, ``respond_with`` and the rule helpers ``last_tool_results``,
  ``available_tool_names``, ``last_user_text``;
- responses: ``text_response``, ``tool_use_response``, ``refusal_response``,
  ``truncated_response``, ``SimulatedToolCall``, ``SimulatedUsage``,
  ``fake_signature`` (message and tool use ids are assigned by the server);
- errors: ``SimulatedHttpError``, ``standard_http_error``;
- streams: ``encode_message_as_events``, ``encode_message_as_event_frames`` (SSE);
- protocol: ``find_protocol_violations`` (the rules the server enforces by default);
- credentials: ``applied_fake_credentials`` (fake credentials, tripwire base URLs);
- assertion errors: ``FakeClaudeError``, ``ScriptExhaustedError``,
  ``UnmatchedRequestError``, ``InvalidSimulationError``, ``EmptyJournalError``,
  ``ServerNotStartedError``.

Invariants
----------
- Standard library only; never imported by any other ``base_harness`` package.
- Never contacts any host other than ``127.0.0.1``.
"""

from base_harness.testing.authorization_parsing import ParsedAuthorization
from base_harness.testing.claude_surfaces import Surface
from base_harness.testing.environment import applied_fake_credentials
from base_harness.testing.fake_claude_server import FakeClaudeServer
from base_harness.testing.messages_protocol_validation import find_protocol_violations
from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.request_inspection import (
    available_tool_names,
    last_tool_results,
    last_user_text,
)
from base_harness.testing.request_journal import RequestJournal, ServerFailure
from base_harness.testing.server_sent_events import (
    encode_message_as_event_frames,
    encode_message_as_events,
)
from base_harness.testing.simulated_content import (
    SimulatedToolCall,
    SimulatedUsage,
    fake_signature,
)
from base_harness.testing.simulated_errors import SimulatedHttpError, standard_http_error
from base_harness.testing.simulated_policies import (
    RoutedPolicy,
    RuleBasedPolicy,
    ScriptedPolicy,
    SimulatedModelPolicy,
    respond_with,
)
from base_harness.testing.simulated_responses import (
    refusal_response,
    text_response,
    tool_use_response,
    truncated_response,
)
from base_harness.testing.testing_errors import (
    EmptyJournalError,
    FakeClaudeError,
    InvalidSimulationError,
    ScriptExhaustedError,
    ServerNotStartedError,
    UnmatchedRequestError,
)

__all__ = [
    "EmptyJournalError",
    "FakeClaudeError",
    "FakeClaudeServer",
    "InvalidSimulationError",
    "ParsedAuthorization",
    "RecordedRequest",
    "RequestJournal",
    "RoutedPolicy",
    "RuleBasedPolicy",
    "ScriptExhaustedError",
    "ScriptedPolicy",
    "ServerFailure",
    "ServerNotStartedError",
    "SimulatedHttpError",
    "SimulatedModelPolicy",
    "SimulatedToolCall",
    "SimulatedUsage",
    "Surface",
    "UnmatchedRequestError",
    "applied_fake_credentials",
    "available_tool_names",
    "encode_message_as_event_frames",
    "encode_message_as_events",
    "fake_signature",
    "find_protocol_violations",
    "last_tool_results",
    "last_user_text",
    "refusal_response",
    "respond_with",
    "standard_http_error",
    "text_response",
    "tool_use_response",
    "truncated_response",
]
