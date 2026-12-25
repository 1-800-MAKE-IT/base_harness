"""Unit tests for ``stream_encoding``: the Messages stream events of a complete message.

Contract under test
-------------------
``stream_events(message)`` for a hand-built thinking block, a text block and a
``tool_use`` block gives, in order: ``message_start``; for each block
``content_block_start``, its deltas (``thinking_delta`` then ``signature_delta``, then
``text_delta``, then ``input_json_delta``) and ``content_block_stop``; then
``message_delta`` and ``message_stop``. A block type it cannot stream raises
``InvalidSimulationError``.

That the real SDK rebuilds the message from these events is checked end to end in
``tests/integration/testing/test_fake_claude_surfaces.py``.

These tests are pure: no server, no HTTP.
"""

from dataclasses import replace
from typing import cast

import pytest

from base_harness.testing import tool_use_reply
from base_harness.testing.simulated_responses import complete_message
from base_harness.testing.stream_encoding import stream_events
from base_harness.testing.testing_errors import InvalidSimulationError

THINKING_BLOCK = {"type": "thinking", "thinking": "One tool.", "signature": "sig_fake"}


def test_thinking_text_and_tool_use_blocks_stream_in_order() -> None:
    reply = tool_use_reply("get_weather", {"city": "Paris"}, text="Checking.")
    reply = replace(reply, content=(THINKING_BLOCK, *reply.content))
    events = stream_events(complete_message(reply, model="claude-opus-5-5"))

    # ``message_delta`` also has a ``delta``, but one without a ``type``.
    described_events = [
        (event["type"], cast(dict[str, object], event.get("delta", {})).get("type"))
        for event in events
    ]

    assert described_events == [
        ("message_start", None),
        ("content_block_start", None),
        ("content_block_delta", "thinking_delta"),
        ("content_block_delta", "signature_delta"),
        ("content_block_stop", None),
        ("content_block_start", None),
        ("content_block_delta", "text_delta"),
        ("content_block_stop", None),
        ("content_block_start", None),
        ("content_block_delta", "input_json_delta"),
        ("content_block_stop", None),
        ("message_delta", None),
        ("message_stop", None),
    ]


def test_an_unknown_block_type_is_refused() -> None:
    message = {"content": [{"type": "image"}], "usage": {"output_tokens": 1}}

    with pytest.raises(InvalidSimulationError, match="'image'"):
        stream_events(message)
