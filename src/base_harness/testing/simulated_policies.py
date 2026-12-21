"""Policies that decide how the simulated model answers each request.

Contract
--------
- ``SimulatedReply``: a ``SimulatedResponse`` or a ``SimulatedError``.
- ``SimulatedModelPolicy`` (``Protocol``): ``respond(request: RecordedRequest) ->
  SimulatedReply``. The server calls it from its handler threads.
- ``ScriptedPolicy(replies)``: one reply per request, in order. Once the script is
  exhausted it raises ``AssertionError("script exhausted")``.
- ``RulePolicy(rules)``: ``rules`` are ``(predicate, reply_builder)`` pairs; the first
  rule whose predicate is true answers with ``reply_builder(request)``. No match raises
  ``AssertionError``.
- ``RoutedPolicy(routes)``: ``routes`` maps a marker to a policy; the first route (in
  mapping order) whose marker is a substring of ``request.system_text`` answers. No
  match raises ``AssertionError``.

Errors
------
- Plain ``AssertionError`` as above. The server turns any exception from a policy into
  HTTP 500 and a journal failure, so the test sees it.

Invariants
----------
- ``ScriptedPolicy`` hands out each reply exactly once, also to concurrent requests
  (advancing a tuple iterator is atomic).
- Policies never mutate the request.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.simulated_errors import SimulatedError
from base_harness.testing.simulated_responses import SimulatedResponse

type SimulatedReply = SimulatedResponse | SimulatedError


class SimulatedModelPolicy(Protocol):
    """Decides the answer to one request that reached the fake server."""

    def respond(self, request: RecordedRequest) -> SimulatedReply:
        """Return the reply, or the HTTP error, for ``request``."""
        ...


# ---- Scripted ---------------------------------------------------------------------------


class ScriptedPolicy:
    """Answers with pre-scripted replies, in order, each exactly once."""

    def __init__(self, replies: Sequence[SimulatedReply]) -> None:
        self._remaining_replies = iter(tuple(replies))

    def respond(self, request: RecordedRequest) -> SimulatedReply:  # noqa: ARG002
        """Return the next scripted reply."""
        reply = next(self._remaining_replies, None)
        if reply is None:
            raise AssertionError("script exhausted")

        return reply


# ---- Rule based -------------------------------------------------------------------------


class RulePolicy:
    """Answers with the reply builder of the first rule whose predicate matches."""

    def __init__(
        self,
        rules: Sequence[
            tuple[
                Callable[[RecordedRequest], bool],
                Callable[[RecordedRequest], SimulatedReply],
            ]
        ],
    ) -> None:
        self._rules = tuple(rules)

    def respond(self, request: RecordedRequest) -> SimulatedReply:
        """Apply the first matching rule."""
        for predicate, reply_builder in self._rules:
            if predicate(request):
                return reply_builder(request)

        raise AssertionError(f"none of the {len(self._rules)} rule(s) matched the request")


# ---- Routed by system prompt marker -----------------------------------------------------


class RoutedPolicy:
    """Delegates to the policy whose marker appears in the system prompt."""

    def __init__(self, routes: Mapping[str, SimulatedModelPolicy]) -> None:
        self._routes = tuple(routes.items())

    def respond(self, request: RecordedRequest) -> SimulatedReply:
        """Delegate to the first route whose marker is in the system prompt."""
        system_text = request.system_text

        for marker, policy in self._routes:
            if marker in system_text:
                return policy.respond(request)

        markers = [marker for marker, _policy in self._routes]

        raise AssertionError(f"no route marker of {markers!r} is in the system prompt")
