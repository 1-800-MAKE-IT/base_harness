"""Unit tests for ``authorization_parsing`` and how records keep its result.

Contract under test
-------------------
- ``parse_authorization`` keeps only the scheme and, for SigV4, the date, region and
  service of a well-formed credential scope (five non-empty parts ending in
  ``aws4_request``; any other terminator or an empty part leaves no scope). A raw key
  without a scheme, ``AWS4-HMAC-SHA256,Credential=...`` and foreign schemes are
  ``"unrecognised"``; nothing secret survives in the result.
- ``parse_authentication`` (used by ``build_recorded_request`` and so by the
  authentication check) parses the first ``Authorization`` header; only without one
  does a non-blank ``x-api-key`` give the ``x-api-key`` scheme. The journal never shows
  a secret, whatever its shape.

These tests are pure: no server, no SDK.
"""

import pytest

from base_harness.testing.authorization_parsing import (
    ParsedAuthorization,
    parse_authentication,
    parse_authorization,
)
from base_harness.testing.recorded_request import build_recorded_request
from base_harness.testing.request_journal import RequestJournal

SECRET = "SECRETVALUE"


def signature_version_4_header(region: str, service: str, key: str = "fake-access-key") -> str:
    return (
        f"AWS4-HMAC-SHA256 Credential={key}/20261214/{region}/{service}/aws4_request, "
        f"SignedHeaders=host;x-amz-date, Signature={SECRET}"
    )


# ---- Parsing ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("   ", None),
        (f"Bearer {SECRET}", ParsedAuthorization(scheme="Bearer")),
        ("Bearer", ParsedAuthorization(scheme="unrecognised")),
        (f"sk-{SECRET}", ParsedAuthorization(scheme="unrecognised")),
        (f"AWS4-HMAC-SHA256,Credential={SECRET}/x", ParsedAuthorization(scheme="unrecognised")),
        (f"Basic {SECRET}", ParsedAuthorization(scheme="unrecognised")),
        (
            signature_version_4_header("us-east-1", "bedrock-mantle", key=SECRET),
            ParsedAuthorization("AWS4-HMAC-SHA256", "20261214", "us-east-1", "bedrock-mantle"),
        ),
        (
            f"AWS4-HMAC-SHA256 Credential={SECRET}//us-east-1/bedrock-mantle/aws4_request",
            ParsedAuthorization(scheme="AWS4-HMAC-SHA256"),
        ),
        (
            f"AWS4-HMAC-SHA256 Credential={SECRET}/20261214/us-east-1/bedrock-mantle/aws5",
            ParsedAuthorization(scheme="AWS4-HMAC-SHA256"),
        ),
    ],
)
def test_parsing_keeps_no_credential_material(
    value: str | None, expected: ParsedAuthorization | None
) -> None:
    parsed = parse_authorization(value)

    assert parsed == expected
    assert SECRET not in repr(parsed)


@pytest.mark.parametrize(
    "secret_header", [f"sk-{SECRET}", f"AWS4-HMAC-SHA256,Credential={SECRET}/20261214"]
)
def test_the_journal_never_shows_a_scheme_less_secret(secret_header: str) -> None:
    journal = RequestJournal()
    journal.record(
        build_recorded_request(
            method="POST",
            path="/anthropic/v1/messages",
            headers=[("Authorization", secret_header)],
            body={},
            surface="bedrock_mantle",
        )
    )

    assert journal.last().authorization_scheme == "unrecognised"
    assert SECRET not in repr(journal)
    assert SECRET not in repr(journal.requests())


def test_the_first_authorization_header_is_the_one_recorded_and_checked() -> None:
    headers = [
        ("authorization", "Bearer some-bedrock-api-key"),
        ("Authorization", signature_version_4_header("us-east-1", "bedrock-mantle")),
    ]
    recorded = build_recorded_request(
        method="POST",
        path="/anthropic/v1/messages",
        headers=headers,
        body={},
        surface="bedrock_mantle",
    )

    assert recorded.authorization == ParsedAuthorization(scheme="Bearer")


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ([("X-Api-Key", SECRET)], ParsedAuthorization(scheme="x-api-key")),
        ([("Authorization", "  "), ("x-api-key", SECRET)], ParsedAuthorization("x-api-key")),
        (
            [("x-api-key", SECRET), ("Authorization", f"Bearer {SECRET}")],
            ParsedAuthorization("Bearer"),
        ),
        ([("x-api-key", "  ")], None),
        ([("Content-Type", "application/json")], None),
    ],
)
def test_an_api_key_header_is_kept_only_as_its_scheme(
    headers: list[tuple[str, str]], expected: ParsedAuthorization | None
) -> None:
    recorded = build_recorded_request(
        method="POST", path="/v1/messages", headers=headers, body={}, surface="anthropic"
    )

    assert parse_authentication(headers) == expected
    assert recorded.authorization == expected
    assert SECRET not in repr(recorded)
