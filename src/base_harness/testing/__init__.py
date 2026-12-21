"""Offline test support: a fake Claude service that the real SDK clients talk to.

Contract
--------
``base_harness.testing`` lets tests run the real ``anthropic`` SDK clients end to end,
offline, against a local stdlib HTTP server that speaks the three Claude surfaces: the
Anthropic API, Bedrock Mantle and bedrock-runtime (JSON and AWS eventstream). It
scripts the model's replies, records what crossed the wire and rejects the protocol
mistakes an agent loop could make. It is test tooling: the library never imports it.

Typical use::

    policy = ScriptedPolicy([text_reply("Hello!")])
    with FakeClaudeServer(policy) as server:
        client = AsyncAnthropic(base_url=server.base_url_for(ClaudeSurface.ANTHROPIC))
        ...
    server.journal.assert_no_failures()

Public names (re-exported here; see each module's docstring):
- server: ``FakeClaudeServer``, ``ClaudeSurface``;
- journal: ``RecordedRequest``, ``RequestJournal``;
- policies: ``SimulatedModelPolicy``, ``SimulatedReply``, ``ScriptedPolicy``,
  ``RulePolicy``, ``RoutedPolicy``;
- replies: ``SimulatedResponse``, ``text_reply``, ``tool_use_reply``,
  ``multi_tool_use_reply``, ``emit_output_reply``, ``refusal_reply``,
  ``max_tokens_reply``;
- errors: ``SimulatedError``, ``rate_limited``, ``overloaded``,
  ``authentication_failed``, ``invalid_request``, ``not_found``;
- safety net: ``applied_fake_credentials``.

Invariants
----------
- Standard library only; it never imports another ``base_harness`` package.
- Never contacts any host other than ``127.0.0.1``.
"""

from base_harness.testing.claude_surfaces import ClaudeSurface
from base_harness.testing.environment import applied_fake_credentials
from base_harness.testing.fake_claude_server import FakeClaudeServer
from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_errors import (
    SimulatedError,
    authentication_failed,
    invalid_request,
    not_found,
    overloaded,
    rate_limited,
)
from base_harness.testing.simulated_policies import (
    RoutedPolicy,
    RulePolicy,
    ScriptedPolicy,
    SimulatedModelPolicy,
    SimulatedReply,
)
from base_harness.testing.simulated_responses import (
    SimulatedResponse,
    emit_output_reply,
    max_tokens_reply,
    multi_tool_use_reply,
    refusal_reply,
    text_reply,
    tool_use_reply,
)

__all__ = [
    "ClaudeSurface",
    "FakeClaudeServer",
    "RecordedRequest",
    "RequestJournal",
    "RoutedPolicy",
    "RulePolicy",
    "ScriptedPolicy",
    "SimulatedError",
    "SimulatedModelPolicy",
    "SimulatedReply",
    "SimulatedResponse",
    "applied_fake_credentials",
    "authentication_failed",
    "emit_output_reply",
    "invalid_request",
    "max_tokens_reply",
    "multi_tool_use_reply",
    "not_found",
    "overloaded",
    "rate_limited",
    "refusal_reply",
    "text_reply",
    "tool_use_reply",
]
