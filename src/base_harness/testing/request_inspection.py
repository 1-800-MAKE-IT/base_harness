"""Read-only helpers for writing policy rules about a recorded request.

Contract
--------
- ``last_tool_results(request) -> tuple[Mapping, ...]``: the ``tool_result`` blocks of
  the last message when it is a user message with block content; ``()`` otherwise.
  This tells a rule "the agent just executed tools, here are their outputs".
- ``available_tool_names(request) -> tuple[str, ...]``: the names of the tools offered
  in the request, in request order (same as ``request.tool_names()``).
- ``last_user_text(request) -> str``: the text of the last user message (a string
  content, or its ``text`` blocks joined with newlines); ``""`` when there is none.

Invariants
----------
- Pure functions: they never mutate the request and never raise on unusual shapes;
  anything that is not the expected shape is skipped.

This module does not decide responses; policies do.
"""

from collections.abc import Mapping

from base_harness.testing.recorded_request import RecordedRequest

# ---- Public helpers ----------------------------------------------------------------------


def last_tool_results(request: RecordedRequest) -> tuple[Mapping[str, object], ...]:
    """The ``tool_result`` blocks of the last message, if it is a user message."""
    messages = request.messages()
    if not messages:
        return ()

    last_message = messages[-1]
    if last_message.get("role") != "user":
        return ()

    return tuple(
        block for block in _content_blocks(last_message) if block.get("type") == "tool_result"
    )


def available_tool_names(request: RecordedRequest) -> tuple[str, ...]:
    """The names of the tools offered in the request."""
    return request.tool_names()


def last_user_text(request: RecordedRequest) -> str:
    """The text of the most recent user message."""
    for message in reversed(request.messages()):
        if message.get("role") != "user":
            continue

        content = message.get("content")
        if isinstance(content, str):
            return content

        texts = [
            block.get("text") for block in _content_blocks(message) if block.get("type") == "text"
        ]

        return "\n".join(text for text in texts if isinstance(text, str))

    return ""


# ---- Content blocks ----------------------------------------------------------------------


def _content_blocks(message: Mapping[str, object]) -> tuple[Mapping[str, object], ...]:
    """The content blocks of a message; ``()`` when content is a plain string."""
    content = message.get("content")
    if not isinstance(content, tuple):
        return ()

    return tuple(block for block in content if isinstance(block, Mapping))
