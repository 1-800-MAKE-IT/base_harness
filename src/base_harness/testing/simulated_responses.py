"""Scripted model replies, and the complete Messages API message the server sends for one.

Contract
--------
- ``SimulatedResponse``: frozen dataclass ``{content, stop_reason, usage}``: what the
  simulated model answers, without the parts the server assigns. A ``stop_reason`` of
  ``None`` is a reply whose stream was cut off.
- Builders, each returning a fresh ``SimulatedResponse``:
  - ``text_reply(text)``: one text block;
  - ``tool_use_reply(tool_name, arguments, *, text=None)``: an optional text block, then
    one ``tool_use`` block;
  - ``multi_tool_use_reply(calls)``: one ``tool_use`` block per ``(name, arguments)``;
  - ``emit_output_reply(arguments)``: ``tool_use_reply("emit_output", arguments)``;
  - ``refusal_reply()``: no content, stop reason ``"refusal"``;
  - ``max_tokens_reply(text)``: one text block, stop reason ``"max_tokens"``.
  Every builder takes ``usage=None``, which means ``DEFAULT_USAGE``.
- ``complete_message(response, *, model) -> dict``: the Messages API message the server
  sends: ``{"id": "msg_" + uuid4().hex, "type": "message", "role": "assistant", "model":
  model, "content": [...], "stop_reason": ..., "stop_sequence": None, "usage": {...}}``.

Invariants
----------
- A ``tool_use`` id is ``"toolu_" + uuid4().hex``, fixed when the reply is built. So
  each reply object is sent once: reusing one (``[reply] * 2``) would repeat its
  ``tool_use`` id, which rule 4 of ``message_validation`` rejects.
- The stop reason is ``"tool_use"`` when a ``tool_use`` block exists, otherwise
  ``"end_turn"``, except for ``refusal_reply`` and ``max_tokens_reply``.
- ``complete_message`` returns plain, JSON-ready dicts and never mutates its input.

This module does no I/O and does not encode streams (see ``stream_encoding``).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType

DEFAULT_USAGE: Mapping[str, object] = MappingProxyType(
    {
        "input_tokens": 10,
        "output_tokens": 5,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }
)


# ---- The reply value --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SimulatedResponse:
    """What the simulated model answers to one request."""

    content: tuple[Mapping[str, object], ...]
    stop_reason: str | None
    usage: Mapping[str, object]


# ---- Builders ---------------------------------------------------------------------------


def text_reply(text: str, *, usage: Mapping[str, object] | None = None) -> SimulatedResponse:
    """A reply holding one text block."""
    return _response((_text_block(text),), usage)


def tool_use_reply(
    tool_name: str,
    arguments: Mapping[str, object],
    *,
    text: str | None = None,
    usage: Mapping[str, object] | None = None,
) -> SimulatedResponse:
    """A reply calling one tool, after an optional text block."""
    text_blocks = () if text is None else (_text_block(text),)

    return _response((*text_blocks, _tool_use_block(tool_name, arguments)), usage)


def multi_tool_use_reply(
    calls: Sequence[tuple[str, Mapping[str, object]]],
    *,
    usage: Mapping[str, object] | None = None,
) -> SimulatedResponse:
    """A reply calling several tools, one ``tool_use`` block per call, in order."""
    content = tuple(_tool_use_block(tool_name, arguments) for tool_name, arguments in calls)

    return _response(content, usage)


def emit_output_reply(
    arguments: Mapping[str, object], *, usage: Mapping[str, object] | None = None
) -> SimulatedResponse:
    """A reply calling the ``emit_output`` tool with ``arguments``."""
    return tool_use_reply("emit_output", arguments, usage=usage)


def refusal_reply(*, usage: Mapping[str, object] | None = None) -> SimulatedResponse:
    """A reply where the model refused: no content."""
    return _response((), usage, stop_reason="refusal")


def max_tokens_reply(text: str, *, usage: Mapping[str, object] | None = None) -> SimulatedResponse:
    """A reply cut off at ``max_tokens`` after ``text``."""
    return _response((_text_block(text),), usage, stop_reason="max_tokens")


# ---- The complete message ---------------------------------------------------------------


def complete_message(response: SimulatedResponse, *, model: str) -> dict[str, object]:
    """A fresh, JSON-ready message for ``response``, with a new id and the requested model."""
    return {
        "id": "msg_" + uuid.uuid4().hex,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [dict(block) for block in response.content],
        "stop_reason": response.stop_reason,
        "stop_sequence": None,
        "usage": dict(response.usage),
    }


# ---- Blocks and assembly ----------------------------------------------------------------


def _text_block(text: str) -> Mapping[str, object]:
    """A ``text`` content block."""
    return {"type": "text", "text": text}


def _tool_use_block(tool_name: str, arguments: Mapping[str, object]) -> Mapping[str, object]:
    """A ``tool_use`` content block with a fresh id."""
    return {
        "type": "tool_use",
        "id": "toolu_" + uuid.uuid4().hex,
        "name": tool_name,
        "input": dict(arguments),
    }


def _response(
    content: tuple[Mapping[str, object], ...],
    usage: Mapping[str, object] | None,
    *,
    stop_reason: str | None = None,
) -> SimulatedResponse:
    """Assemble a reply; ``stop_reason=None`` means the natural one for ``content``."""
    if stop_reason is None:
        has_tool_use = any(block["type"] == "tool_use" for block in content)
        stop_reason = "tool_use" if has_tool_use else "end_turn"

    return SimulatedResponse(
        content=content,
        stop_reason=stop_reason,
        usage=usage if usage is not None else DEFAULT_USAGE,
    )
