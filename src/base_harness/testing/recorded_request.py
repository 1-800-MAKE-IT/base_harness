"""An immutable record of one request that reached the fake Claude server.

Contract
--------
``RecordedRequest``: frozen dataclass with
- ``surface``: the ``ClaudeSurface`` its path routed to;
- ``path``: the request path, as sent;
- ``headers``: the request headers, names lower-cased;
- ``body``: the parsed JSON object;
- ``streaming``: ``body.get("stream") is True`` on ANTHROPIC and BEDROCK_MANTLE, and the
  routed ``runtime_streaming`` on BEDROCK_RUNTIME.
The server (``request_handler``) builds it; tests and policies only read it.

Read-only properties, for writing assertions and policy rules:
- ``model_identifier``: ``body["model"]``, or the path model id on BEDROCK_RUNTIME
  (whose body carries no ``model``);
- ``messages``: the ``messages`` list as a tuple;
- ``system_text``: the text of a string ``system``, or the text blocks of a block-list
  ``system`` joined with newlines; ``""`` when absent;
- ``tool_names``: the ``name`` of every declared tool, in request order;
- ``last_user_text``: the text of the last user message (a string content, or its text
  blocks joined with newlines); ``""`` when there is none;
- ``last_tool_results``: the ``tool_result`` blocks of the last user message.

Invariants
----------
- The properties trust the body's shape: the server validates it before any policy
  reads it (unless ``validate_protocol`` is off, which only the validators' own tests
  use).

This module does no HTTP and no validation.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from base_harness.testing.claude_surfaces import ClaudeSurface, RoutedRequest, route_request

# ---- The record -------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecordedRequest:
    """One request as the fake server saw it."""

    surface: ClaudeSurface
    path: str
    headers: Mapping[str, str]
    body: Mapping[str, object]
    streaming: bool

    # ---- Model and conversation ---------------------------------------------------------

    @property
    def model_identifier(self) -> str:
        """The model id: from the body, or from the path on bedrock-runtime."""
        if self.surface is ClaudeSurface.BEDROCK_RUNTIME:
            # A recorded request's path always routes, and a runtime route carries the id.
            routed_request = cast(RoutedRequest, route_request(self.path))
            return cast(str, routed_request.path_model_identifier)

        # The request validator checks that ``model`` is a non-empty string.
        return cast(str, self.body["model"])

    @property
    def messages(self) -> tuple[Mapping[str, object], ...]:
        """The conversation messages, in order."""
        return tuple(cast(Sequence[Mapping[str, object]], self.body.get("messages", ())))

    @property
    def system_text(self) -> str:
        """The system prompt as plain text."""
        system = self.body.get("system", "")
        if isinstance(system, str):
            return system

        return _joined_text(cast(Sequence[Mapping[str, object]], system))

    @property
    def tool_names(self) -> tuple[str, ...]:
        """The names of the declared tools, in order."""
        tools = cast(Sequence[Mapping[str, object]], self.body.get("tools", ()))

        return tuple(cast(str, tool["name"]) for tool in tools)

    # ---- The last user message ----------------------------------------------------------

    @property
    def last_user_text(self) -> str:
        """The text of the most recent user message."""
        return _joined_text(self._last_user_blocks())

    @property
    def last_tool_results(self) -> tuple[Mapping[str, object], ...]:
        """The ``tool_result`` blocks of the most recent user message."""
        return tuple(
            block for block in self._last_user_blocks() if block.get("type") == "tool_result"
        )

    def _last_user_blocks(self) -> tuple[Mapping[str, object], ...]:
        """The content blocks of the last user message; a string is one text block."""
        for message in reversed(self.messages):
            if message.get("role") != "user":
                continue

            content = message.get("content")
            if isinstance(content, str):
                return ({"type": "text", "text": content},)

            return tuple(cast(Sequence[Mapping[str, object]], content))

        return ()


# ---- Text -------------------------------------------------------------------------------


def _joined_text(blocks: Sequence[Mapping[str, object]]) -> str:
    """The ``text`` of every text block, joined with newlines."""
    texts = [cast(str, block["text"]) for block in blocks if block.get("type") == "text"]

    return "\n".join(texts)
