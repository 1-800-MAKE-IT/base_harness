"""Unit tests for ``base_harness.testing.recorded_request``.

Contract under test
-------------------
- ``build_recorded_request`` keeps only the credential-free ``ParsedAuthorization`` of
  the first ``Authorization`` header (never its value) and lowercases header names.
- ``RecordedRequest`` deep-freezes its body on construction (mappings become read-only,
  lists become tuples) and is itself immutable.
- ``model_identifier`` is the wire model id of each surface: the body ``model`` on
  ``anthropic`` and ``bedrock_mantle``, the URL-decoded path segment on
  ``bedrock_runtime``; ``is_streaming`` is a literal ``"stream": true`` in the body, or
  the ``invoke-with-response-stream`` path on ``bedrock_runtime``.
- The helpers ``system_text()``, ``tool_names()`` and ``messages()`` read the Messages
  API body and tolerate missing fields.

These tests are pure: no server, no SDK.
"""

import dataclasses
from types import MappingProxyType
from typing import cast

import pytest

from base_harness.testing import Surface
from base_harness.testing.authorization_parsing import ParsedAuthorization
from base_harness.testing.recorded_request import (
    RecordedRequest,
    build_recorded_request,
)

SIGNED_AUTHORIZATION = (
    "AWS4-HMAC-SHA256 Credential=fake-access-key/20261214/us-east-1/bedrock-mantle/"
    "aws4_request, SignedHeaders=host;x-amz-date, Signature=0123456789abcdef"
)


def build_mantle_request(body: dict[str, object], *, signed: bool = True) -> RecordedRequest:
    headers = [("Content-Type", "application/json"), ("X-Amz-Date", "20261214T000000Z")]
    if signed:
        headers.append(("Authorization", SIGNED_AUTHORIZATION))

    return build_recorded_request(
        method="POST",
        path="/anthropic/v1/messages",
        headers=headers,
        body=body,
        surface="bedrock_mantle",
    )


# ---- Authorization and headers --------------------------------------------------------


def test_build_keeps_only_the_authorization_scheme() -> None:
    request = build_mantle_request({"model": "anthropic.claude-opus-5-5"})

    assert request.authorization == ParsedAuthorization(
        scheme="AWS4-HMAC-SHA256",
        signed_date="20261214",
        signed_region="us-east-1",
        signed_service="bedrock-mantle",
    )
    assert request.authorization_scheme == "AWS4-HMAC-SHA256"
    assert {"authorization", "x-amz-date", "content-type"} <= request.header_names
    assert "Signature=" not in repr(request)
    assert "Credential=" not in repr(request)
    assert "fake-access-key" not in repr(request)


def test_build_without_authorization_has_no_scheme() -> None:
    request = build_mantle_request({}, signed=False)

    assert request.authorization is None
    assert request.authorization_scheme is None
    assert "authorization" not in request.header_names


def test_direct_construction_lowercases_header_names() -> None:
    request = RecordedRequest(
        method="POST",
        path="/anthropic/v1/messages",
        header_names=frozenset({"Content-Type", "X-Amz-Date"}),
        authorization=None,
        body={"messages": [{"role": "user", "content": "hi"}]},
        surface="bedrock_mantle",
    )

    assert request.header_names == frozenset({"content-type", "x-amz-date"})
    assert isinstance(request.body["messages"], tuple)


# ---- Immutability ---------------------------------------------------------------------


def test_body_is_deep_frozen_and_detached_from_the_input() -> None:
    original_body: dict[str, object] = {
        "model": "anthropic.claude-opus-5-5",
        "messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}],
    }
    request = build_mantle_request(original_body)
    original_body["model"] = "changed-after-recording"

    assert isinstance(request.body, MappingProxyType)
    assert request.body["model"] == "anthropic.claude-opus-5-5"

    first_message = request.messages()[0]
    assert isinstance(first_message, MappingProxyType)
    assert isinstance(first_message["content"], tuple)

    with pytest.raises(TypeError):
        cast("dict[str, object]", request.body)["model"] = "mutated"


def test_record_is_a_frozen_dataclass() -> None:
    request = build_mantle_request({})

    with pytest.raises(dataclasses.FrozenInstanceError):
        request.path = "/elsewhere"  # type: ignore[misc]  # proving immutability


# ---- Body helpers ---------------------------------------------------------------------


def record(surface: Surface, path: str, body: dict[str, object]) -> RecordedRequest:
    return build_recorded_request(method="POST", path=path, headers=[], body=body, surface=surface)


@pytest.mark.parametrize(
    ("surface", "path", "body", "expected_model"),
    [
        ("anthropic", "/v1/messages", {"model": "claude-opus-5-5"}, "claude-opus-5-5"),
        ("bedrock_mantle", "/anthropic/v1/messages", {"model": 5}, None),
        (
            "bedrock_runtime",
            "/model/us.anthropic.m-v1%3A0/invoke",
            {"model": "x"},
            "us.anthropic.m-v1:0",
        ),
        ("bedrock_runtime", "/model/plain/invoke-with-response-stream", {}, "plain"),
        ("bedrock_runtime", "/model//invoke", {"model": "x"}, None),
    ],
)
def test_wire_model_identifier_per_surface(
    surface: Surface, path: str, body: dict[str, object], expected_model: str | None
) -> None:
    assert record(surface, path, body).model_identifier == expected_model


@pytest.mark.parametrize(
    ("surface", "path", "body", "expected"),
    [
        ("anthropic", "/v1/messages", {"stream": True}, True),
        ("anthropic", "/v1/messages", {"stream": "true"}, False),
        ("bedrock_mantle", "/anthropic/v1/messages", {}, False),
        ("bedrock_runtime", "/model/m/invoke-with-response-stream", {}, True),
        ("bedrock_runtime", "/model/m/invoke", {"stream": True}, False),
    ],
)
def test_is_streaming_per_surface(
    surface: Surface, path: str, body: dict[str, object], expected: bool
) -> None:
    assert record(surface, path, body).is_streaming is expected


def test_system_text_reads_strings_and_text_blocks() -> None:
    plain = build_mantle_request({"system": "You are terse."})
    blocks = build_mantle_request(
        {
            "system": [
                {"type": "text", "text": "First part."},
                {"type": "text", "text": "Second part.", "cache_control": {"type": "ephemeral"}},
            ]
        }
    )

    assert plain.system_text() == "You are terse."
    assert blocks.system_text() == "First part.\nSecond part."
    assert build_mantle_request({}).system_text() == ""


def test_tool_names_and_messages_tolerate_missing_fields() -> None:
    request = build_mantle_request(
        {
            "tools": [{"name": "get_weather", "input_schema": {}}, {"name": "emit_output"}],
            "messages": [{"role": "user", "content": "hi"}, "not-a-message"],
        }
    )

    assert request.tool_names() == ("get_weather", "emit_output")
    assert len(request.messages()) == 1
    assert build_mantle_request({}).tool_names() == ()
    assert build_mantle_request({}).messages() == ()
