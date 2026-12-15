"""Unit tests: each content and cache rule rejects its known-bad body with one message.

Contract under test
-------------------
``find_protocol_violations`` reports exactly one readable violation for each body
below, each body breaking exactly one rule: missing, empty or malformed content,
non-object blocks, empty or whitespace text, citations in a user message, document or
image blocks in an assistant message, thinking blocks without a signature or with an
edited (``sig_``) signature, redacted thinking without data, more than 4 cache markers
(counting markers nested in ``tool_result`` content), and 1-hour cache TTLs after a
5-minute one (reported once, at the first offender). Several violations are all
reported, in a stable order.

Structure and pairing rules live in ``test_fake_claude_protocol_violations``. Every
body is built fresh per test (no shared mutable data).
"""

from collections.abc import Callable

import pytest

from base_harness.testing.messages_protocol_validation import find_protocol_violations
from base_harness.testing.simulated_content import fake_signature


def user(content: object) -> dict[str, object]:
    return {"role": "user", "content": content}


def assistant(content: object) -> dict[str, object]:
    return {"role": "assistant", "content": content}


def text(value: str, **extra: object) -> dict[str, object]:
    return {"type": "text", "text": value, **extra}


def cached(ttl: str | None = None) -> dict[str, object]:
    return {"type": "ephemeral"} if ttl is None else {"type": "ephemeral", "ttl": ttl}


def thinking(value: str, signature: object) -> dict[str, object]:
    return {"type": "thinking", "thinking": value, "signature": signature}


def body(*messages: dict[str, object], **extra: object) -> dict[str, object]:
    return {"model": "m", "messages": [*messages], **extra}


def with_reply(*blocks: object) -> dict[str, object]:
    """A user question, an assistant reply made of ``blocks``, then a user follow-up."""
    return body(user("Question?"), assistant([*blocks]), user("Thanks."))


def five_markers_body() -> dict[str, object]:
    """Five cache markers, two of them nested in a tool_result's content."""
    tool_use = {"type": "tool_use", "id": "t1", "name": "get_weather", "input": {}}
    nested = [text("18C", cache_control=cached()), text("Dry", cache_control=cached())]
    result = {"type": "tool_result", "tool_use_id": "t1", "content": nested}

    return body(
        user([text("Go", cache_control=cached())]),
        assistant([tool_use]),
        user([result]),
        tools=[{"name": "get_weather", "input_schema": {"type": "object"}}],
        system=[text("Terse.", cache_control=cached())],
        cache_control=cached(),
    )


BAD_BODIES = (
    pytest.param(
        lambda: body({"role": "user"}),
        "messages[0] (user) has empty content; every message needs content.",
        id="missing-content",
    ),
    pytest.param(lambda: body(user("")), "messages[0] (user) has empty content", id="empty-str"),
    pytest.param(
        lambda: body(user("Hi"), assistant([]), user("Again?")),
        "messages[1] (assistant) has empty content",
        id="empty-list-content",
    ),
    pytest.param(
        lambda: body(user({"type": "text", "text": "Hi"})),
        "messages[0] content must be a string or a list of content blocks, not dict.",
        id="object-content",
    ),
    pytest.param(
        lambda: body(user(["Hi"])),
        "messages[0].content[0] is not a content block object.",
        id="string-block",
    ),
    pytest.param(
        lambda: body(user([text(" \n")])),
        "messages[0].content[0] has empty text; text content must contain non-whitespace text.",
        id="whitespace-text-block",
    ),
    pytest.param(lambda: body(user("   ")), "messages[0] has empty text", id="whitespace-str"),
    pytest.param(
        lambda: body(user([text("Quote", citations=[{"type": "char_location"}])])),
        "messages[0].content[0] is a user text block with citations.",
        id="citations-in-user-message",
    ),
    pytest.param(
        lambda: with_reply({"type": "document", "source": {"type": "text", "data": "x"}}),
        "messages[1].content[0] is a 'document' block in a 'assistant' message; document and "
        "image blocks are only allowed in user messages.",
        id="document-in-assistant",
    ),
    pytest.param(
        lambda: with_reply({"type": "image", "source": {}}, text("See above.")),
        "messages[1].content[0] is a 'image' block in a 'assistant' message",
        id="image-in-assistant",
    ),
    pytest.param(
        lambda: with_reply({"type": "thinking", "thinking": "Hmm"}, text("Yes.")),
        "messages[1].content[0] is a thinking block without a string 'thinking' and a "
        "non-empty string 'signature'; send thinking blocks back exactly as received.",
        id="thinking-without-signature",
    ),
    pytest.param(
        lambda: with_reply(thinking("Hmm, edited", fake_signature("Hmm")), text("Yes.")),
        "messages[1].content[0] is a thinking block whose signature does not match its "
        "thinking; thinking blocks must be sent back unchanged.",
        id="edited-thinking",
    ),
    pytest.param(
        lambda: with_reply({"type": "redacted_thinking", "data": ""}, text("Yes.")),
        "messages[1].content[0] is a redacted_thinking block without a non-empty string 'data'.",
        id="redacted-thinking-without-data",
    ),
    pytest.param(five_markers_body, "5 cache_control markers found", id="five-markers-two-nested"),
    pytest.param(
        lambda: body(
            user([text("Hi", cache_control=cached("1h")), text("Bye", cache_control=cached("1h"))]),
            system=[text("Terse.", cache_control=cached())],
        ),
        "cache_control at messages[0].content[0] has ttl '1h' but comes after a ttl '5m' "
        "marker at system[0]; 1-hour entries must come before 5-minute entries.",
        id="two-one-hour-markers-after-five-minutes-reported-once",
    ),
)


@pytest.mark.parametrize(("build_body", "expected_message"), BAD_BODIES)
def test_each_rule_reports_its_violation(
    build_body: Callable[[], dict[str, object]], expected_message: str
) -> None:
    violations = find_protocol_violations(build_body())

    assert len(violations) == 1, violations
    assert violations[0].startswith(expected_message)


def test_a_five_marker_violation_lists_every_marker_location_in_prompt_order() -> None:
    assert find_protocol_violations(five_markers_body()) == (
        "5 cache_control markers found (system[0], messages[0].content[0], "
        "messages[2].content[0].content[0], messages[2].content[0].content[1], top-level "
        "cache_control); at most 4 are allowed.",
    )


def test_several_violations_are_all_reported_in_a_stable_order() -> None:
    bad_body = body(assistant([]), user(""), temperature=0.1, tool_choice={"type": "any"})

    violations = find_protocol_violations(bad_body)

    assert violations == find_protocol_violations(bad_body)
    assert [violation.split(" ")[0] for violation in violations] == [
        "'temperature'",
        "tool_choice",
        "messages[0]",
        "messages[0]",
        "messages[1]",
    ]
