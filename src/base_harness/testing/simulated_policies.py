"""Policies that decide how the fake Claude server answers each request.

Contract
--------
- ``SimulatedResult``: a response dict (``Mapping``) or a ``SimulatedHttpError``.
- ``ResponseFactory``: ``Callable[[RecordedRequest], SimulatedResult]``.
- ``SimulatedModelPolicy`` (runtime-checkable ``Protocol``):
  ``respond(request: RecordedRequest) -> SimulatedResult``. The server calls it from
  handler threads, possibly concurrently.
- ``PolicyOrFactory``: a policy or a factory; ``respond_with(handler, request)`` calls
  either kind.
- ``ScriptedPolicy(responses)``: answers with the scripted items in order. An item is a
  response dict, a ``SimulatedHttpError``, or a policy or factory that answers the
  request it is used for (``respond_with``). ``remaining_count`` tells how many items
  are left. Past the end it raises ``ScriptExhaustedError`` (an ``AssertionError``);
  the server turns that into HTTP 500 and flags it in the journal.
- ``RuleBasedPolicy(rules, fallback=None)``: ``rules`` are ``(predicate, handler)``
  pairs; the first predicate returning true wins, else ``fallback`` answers, else
  ``UnmatchedRequestError`` is raised.
- ``RoutedPolicy(routes, *, default=None)``: ``routes`` maps a marker substring to a
  handler; the first marker (in mapping order) found in ``request.system_text()`` wins,
  else ``default`` answers, else ``UnmatchedRequestError`` is raised. Empty markers are
  rejected with ``InvalidSimulationError`` because they would match every request.

Invariants
----------
- ``ScriptedPolicy`` hands out each item exactly once, also under concurrent requests.
- Policies never mutate the request or the scripted items.

Predicate helpers for rules live in ``request_inspection``.
"""

import threading
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol, runtime_checkable

from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.simulated_errors import SimulatedHttpError
from base_harness.testing.testing_errors import (
    InvalidSimulationError,
    ScriptExhaustedError,
    UnmatchedRequestError,
)

type SimulatedResult = Mapping[str, object] | SimulatedHttpError
type ResponseFactory = Callable[[RecordedRequest], SimulatedResult]
type RulePredicate = Callable[[RecordedRequest], bool]


@runtime_checkable
class SimulatedModelPolicy(Protocol):
    """Decides the answer to one request that reached the fake server."""

    def respond(self, request: RecordedRequest) -> SimulatedResult:
        """Return a response dict or a simulated HTTP error for ``request``."""
        ...


type PolicyOrFactory = SimulatedModelPolicy | ResponseFactory
type ScriptedItem = Mapping[str, object] | SimulatedHttpError | PolicyOrFactory


def respond_with(handler: PolicyOrFactory, request: RecordedRequest) -> SimulatedResult:
    """Answer ``request`` with a policy (via ``respond``) or a plain factory."""
    if isinstance(handler, SimulatedModelPolicy):
        return handler.respond(request)

    return handler(request)


# ---- Scripted -------------------------------------------------------------------------


class ScriptedPolicy:
    """Answers with pre-scripted items, in order, each exactly once."""

    def __init__(self, responses: Sequence[ScriptedItem]) -> None:
        self._responses = tuple(responses)
        self._lock = threading.Lock()
        self._next_position = 0

    @property
    def remaining_count(self) -> int:
        """How many scripted items have not been used yet."""
        with self._lock:
            return len(self._responses) - self._next_position

    def respond(self, request: RecordedRequest) -> SimulatedResult:
        """Return the next scripted item, asking it first when it is a policy or factory."""
        with self._lock:
            position = self._next_position
            if position >= len(self._responses):
                raise ScriptExhaustedError(
                    f"ScriptedPolicy received request number {position + 1} "
                    f"(model {request.model_identifier!r}, path {request.path!r}) but only "
                    f"{len(self._responses)} response(s) were scripted. Add a response, or "
                    "check why the code under test made an extra model call."
                )

            self._next_position = position + 1

        item = self._responses[position]

        if isinstance(item, SimulatedHttpError | Mapping):
            return item

        return respond_with(item, request)


# ---- Rule based -----------------------------------------------------------------------


class RuleBasedPolicy:
    """Answers with the handler of the first rule whose predicate matches."""

    def __init__(
        self,
        rules: Sequence[tuple[RulePredicate, PolicyOrFactory]],
        fallback: PolicyOrFactory | None = None,
    ) -> None:
        self._rules = tuple(rules)
        self._fallback = fallback

    def respond(self, request: RecordedRequest) -> SimulatedResult:
        """Apply the first matching rule, else the fallback."""
        for predicate, handler in self._rules:
            if predicate(request):
                return respond_with(handler, request)

        if self._fallback is None:
            raise UnmatchedRequestError(
                f"RuleBasedPolicy: none of its {len(self._rules)} rule(s) matched the request "
                f"to model {request.model_identifier!r}, and no fallback was given."
            )

        return respond_with(self._fallback, request)


# ---- Routed by system prompt marker ---------------------------------------------------


class RoutedPolicy:
    """Answers with the handler whose marker appears in the system prompt."""

    def __init__(
        self,
        routes: Mapping[str, PolicyOrFactory],
        *,
        default: PolicyOrFactory | None = None,
    ) -> None:
        if any(not marker for marker in routes):
            raise InvalidSimulationError(
                "RoutedPolicy markers must not be empty: an empty marker matches every "
                "system prompt. Use default= for the catch-all route."
            )

        self._routes = tuple(routes.items())
        self._default = default

    def respond(self, request: RecordedRequest) -> SimulatedResult:
        """Route by the first marker found in the system prompt, else the default."""
        system_text = request.system_text()

        for marker, handler in self._routes:
            if marker in system_text:
                return respond_with(handler, request)

        if self._default is None:
            markers = [marker for marker, _handler in self._routes]
            raise UnmatchedRequestError(
                f"RoutedPolicy: no marker of {markers!r} appears in the system prompt, "
                "and no default route was given."
            )

        return respond_with(self._default, request)
