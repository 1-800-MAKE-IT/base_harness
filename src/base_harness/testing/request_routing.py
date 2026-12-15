"""Map an HTTP method and path to the surface and operation the fake server simulates.

Contract
--------
- ``FakeRoute``: frozen dataclass ``{surface, operation}`` where ``operation`` is
  ``"messages"`` (create a message, as JSON or as a stream) or ``"count_tokens"``.
- ``RouteRejection``: frozen dataclass ``{status, error_type, message}`` for requests the
  fake server does not serve.
- ``resolve_route(method, path) -> FakeRoute | RouteRejection``, by path only:
  - ``POST /v1/messages`` and ``/v1/messages/count_tokens`` -> ``anthropic``;
  - ``POST /anthropic/v1/messages`` and ``/anthropic/v1/messages/count_tokens`` ->
    ``bedrock_mantle``;
  - ``POST /model/{model}/invoke`` and ``/model/{model}/invoke-with-response-stream``
    -> ``bedrock_runtime`` ``messages`` (whether it streams is decided by the path, see
    ``RecordedRequest.is_streaming``);
  - anything else -> 404 ``not_found_error`` listing the supported routes.

Invariants
----------
- Each surface's paths carry exactly the prefix of its real base URL, so a client
  configured with a wrong base URL fails here (404) or at authentication, as it would
  against the real service.
- ``path`` must already be stripped of its query string.

This module does not parse bodies or check authorization.
"""

from dataclasses import dataclass
from typing import Literal

from base_harness.testing.claude_surfaces import (
    COUNT_TOKENS_PATH,
    MANTLE_BASE_PATH,
    MESSAGES_PATH,
    RUNTIME_INVOKE_OPERATION,
    RUNTIME_STREAM_OPERATION,
    Surface,
    split_runtime_path,
)

type RouteOperation = Literal["messages", "count_tokens"]

NOT_FOUND_STATUS = 404
RUNTIME_OPERATIONS = frozenset({RUNTIME_INVOKE_OPERATION, RUNTIME_STREAM_OPERATION})

SUPPORTED_ROUTES_TEXT = (
    "Supported: POST /v1/messages[/count_tokens] (anthropic), "
    "POST /anthropic/v1/messages[/count_tokens] (bedrock_mantle), "
    "POST /model/{model}/invoke[-with-response-stream] (bedrock_runtime). "
    "Point each client at server.base_url_for(surface)."
)


# ---- Route values ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FakeRoute:
    """A request the fake server serves."""

    surface: Surface
    operation: RouteOperation


@dataclass(frozen=True, slots=True)
class RouteRejection:
    """A request the fake server refuses, with the error it answers."""

    status: int
    error_type: str
    message: str


# ---- Resolution --------------------------------------------------------------------------


def resolve_route(method: str, path: str) -> FakeRoute | RouteRejection:
    """Decide which surface and operation serve ``method`` and ``path``.

    Args:
        method: The HTTP method.
        path: The request path without query string.

    Returns:
        The route, or the rejection to answer with.
    """
    if method != "POST":
        return _not_found(f"The fake Claude server only serves POST, got {method} {path}.")

    messages_route = _messages_route(path)
    if messages_route is not None:
        return messages_route

    runtime_path = split_runtime_path(path)
    if runtime_path is not None and runtime_path.operation in RUNTIME_OPERATIONS:
        return FakeRoute(surface="bedrock_runtime", operation="messages")

    return _not_found(f"No fake Claude route for POST {path}.")


def _messages_route(path: str) -> FakeRoute | None:
    """The ``anthropic`` or ``bedrock_mantle`` route of a Messages API path, if any."""
    surface: Surface = "anthropic"
    surface_path = path

    if path.startswith(MANTLE_BASE_PATH):
        surface = "bedrock_mantle"
        surface_path = path.removeprefix(MANTLE_BASE_PATH)

    if surface_path == MESSAGES_PATH:
        return FakeRoute(surface=surface, operation="messages")

    if surface_path == COUNT_TOKENS_PATH:
        return FakeRoute(surface=surface, operation="count_tokens")

    return None


def _not_found(reason: str) -> RouteRejection:
    """A 404 rejection that also lists the supported routes."""
    return RouteRejection(
        status=NOT_FOUND_STATUS,
        error_type="not_found_error",
        message=f"{reason} {SUPPORTED_ROUTES_TEXT}",
    )
