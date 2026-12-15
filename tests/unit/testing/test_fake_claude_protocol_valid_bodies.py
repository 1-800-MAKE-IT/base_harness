"""Unit tests: well-formed Messages bodies produce no protocol violations.

Contract under test
-------------------
``find_protocol_violations`` returns ``()`` for valid conversations, including:
- a multi-turn agent loop with fake-signed thinking, text and tool use, answered tool
  results and a follow-up task, ending with a user message;
- parallel tool calls answered by several ``tool_result`` blocks in one user message,
  followed by text in the same message;
- consecutive user messages (legal: the API merges them) and mid-conversation system
  messages right after a user message, as the last message or before an assistant;
- exactly 4 cache markers (tools, system, message block, top-level) with 1-hour TTLs
  before 5-minute ones, ``tool_choice`` ``auto`` and ``none``, a null ``cache_control``;
- adaptive thinking, a foreign (non-``sig_``) signature, redacted thinking with data,
  assistant text with citations, a user document and image;
- nameless non-custom tools (``mcp_toolset``, a computer toolset): they are not
  name-checked, and a ``tool_use`` of any name is accepted, since the fake cannot know
  the tools such a toolset provides;
- a bedrock-runtime body (``anthropic_version``, no ``model``) and a deep-frozen body.

Every body is built fresh per test (no shared mutable data).
"""

from collections.abc import Callable

import pytest

from base_harness.testing.frozen_json import freeze_json_object
from base_harness.testing.messages_protocol_validation import find_protocol_violations
from base_harness.testing.simulated_content import fake_signature


def tools() -> list[dict[str, object]]:
    return [
        {"name": "get_weather", "input_schema": {"type": "object"}},
        {"name": "get-time_2", "input_schema": {"type": "object"}},
    ]


def user(content: object) -> dict[str, object]:
    return {"role": "user", "content": content}


def assistant(content: object) -> dict[str, object]:
    return {"role": "assistant", "content": content}


def system(content: object) -> dict[str, object]:
    return {"role": "system", "content": content}


def text(value: str, **extra: object) -> dict[str, object]:
    return {"type": "text", "text": value, **extra}


def tool_use(identifier: str, name: str = "get_weather") -> dict[str, object]:
    return {"type": "tool_use", "id": identifier, "name": name, "input": {"city": "Paris"}}


def tool_result(identifier: str) -> dict[str, object]:
    return {"type": "tool_result", "tool_use_id": identifier, "content": "18C"}


def thinking(value: str) -> dict[str, object]:
    return {"type": "thinking", "thinking": value, "signature": fake_signature(value)}


def cached(ttl: str = "5m") -> dict[str, object]:
    return {"type": "ephemeral", "ttl": ttl}


def agent_loop_body() -> dict[str, object]:
    return {
        "model": "m",
        "tools": tools(),
        "thinking": {"type": "adaptive"},
        "messages": [
            user("Weather in Paris?"),
            assistant([thinking("Need a tool."), text("Checking."), tool_use("t1")]),
            user([tool_result("t1")]),
            assistant([thinking("Done."), text("18C.")]),
            user("And the time?"),
        ],
    }


VALID_BODIES = (
    pytest.param(agent_loop_body, id="agent-loop"),
    pytest.param(
        lambda: {
            "model": "m",
            "tools": tools(),
            "tool_choice": {"type": "auto", "disable_parallel_tool_use": False},
            "messages": [
                user("Weather and time?"),
                assistant([tool_use("t1"), tool_use("t2", name="get-time_2")]),
                user([tool_result("t1"), tool_result("t2"), text("Also be brief.")]),
            ],
        },
        id="parallel-tool-results",
    ),
    pytest.param(
        lambda: {
            "model": "m",
            "tools": tools(),
            "tool_choice": {"type": "none"},
            "messages": [
                user("First part."),
                user("Second part."),
                system("Answer in French."),
                assistant([tool_use("t1")]),
                user([tool_result("t1")]),
                user("Follow-up in a separate message."),
                system("Be terse from now on."),
            ],
        },
        id="merged-users-and-system-messages",
    ),
    pytest.param(
        lambda: {
            "model": "m",
            "tools": [{**tools()[0], "cache_control": cached("1h")}],
            "system": [text("You are terse.", cache_control=cached("1h"))],
            "cache_control": {"type": "ephemeral"},
            "messages": [
                user([text("Hi", cache_control=cached())]),
                assistant([text("Hello", cache_control=None)]),
                user("Bye"),
            ],
        },
        id="four-cache-markers-long-ttl-first",
    ),
    pytest.param(
        lambda: {
            "model": "m",
            "messages": [
                user([{"type": "document", "source": {}}, {"type": "image", "source": {}}]),
                assistant(
                    [
                        {"type": "thinking", "thinking": "Hmm", "signature": "EqQBCkYIBxgC"},
                        {"type": "redacted_thinking", "data": "opaque"},
                        text("Paris.", citations=[{"type": "char_location"}]),
                    ]
                ),
                user("Thanks."),
            ],
        },
        id="documents-citations-and-foreign-thinking",
    ),
    pytest.param(
        lambda: {
            "model": "m",
            "tools": [
                {"type": "mcp_toolset", "mcp_server_name": "files"},
                {"type": "computer_toolset_20260801"},
                {"type": "web_search_20260209", "name": "web_search"},
            ],
            "messages": [
                user("List my files."),
                assistant([tool_use("t1", name="list_files_from_the_mcp_server")]),
                user([tool_result("t1")]),
            ],
        },
        id="nameless-toolsets-make-tool-names-unknown",
    ),
    pytest.param(
        lambda: {"anthropic_version": "2026-10-21", "max_tokens": 64, "messages": [user("Hi")]},
        id="bedrock-runtime-body",
    ),
)


@pytest.mark.parametrize("build_body", VALID_BODIES)
def test_valid_bodies_have_no_violations(build_body: Callable[[], dict[str, object]]) -> None:
    assert find_protocol_violations(build_body()) == ()


def test_deep_frozen_bodies_are_validated_the_same_way() -> None:
    frozen_valid = freeze_json_object(agent_loop_body())
    frozen_invalid = freeze_json_object(
        {"model": "m", "tools": tools(), "messages": [user("Go"), assistant([tool_use("t1")])]}
    )

    assert find_protocol_violations(frozen_valid) == ()
    assert len(find_protocol_violations(frozen_invalid)) == 1
