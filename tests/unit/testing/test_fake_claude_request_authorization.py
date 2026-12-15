"""Unit tests for ``request_authorization``: what each surface's real service accepts.

Contract under test
-------------------
- ``anthropic`` accepts ``Authorization: Bearer`` and, with no ``Authorization`` header,
  an ``x-api-key`` header; it refuses no credentials, SigV4 (even next to an
  ``x-api-key``) and unrecognised schemes with 401 ``authentication_error``.
- ``bedrock_mantle`` and ``bedrock_runtime`` accept Bearer tokens and SigV4 scopes naming
  the server's region and their own signing service (``bedrock-mantle``, ``bedrock``);
  they refuse missing, blank, ``x-api-key``-only, unrecognised, malformed (including
  empty scope segments), wrong-region and wrong-service headers with 403
  ``permission_error``.
- No message ever echoes credential material.

These tests are pure: no server, no SDK.
"""

import pytest

from base_harness.testing import Surface
from base_harness.testing.authorization_parsing import parse_authentication
from base_harness.testing.request_authorization import (
    AuthorizationRejection,
    authorization_rejection,
)

SECRET = "SECRETVALUE"


def signature_version_4_header(region: str, service: str, key: str = "fake-access-key") -> str:
    return (
        f"AWS4-HMAC-SHA256 Credential={key}/20261214/{region}/{service}/aws4_request, "
        f"SignedHeaders=host;x-amz-date, Signature={SECRET}"
    )


def rejection_for(
    authorization: str | None,
    surface: Surface = "bedrock_mantle",
    *,
    has_api_key_header: bool = False,
) -> AuthorizationRejection | None:
    headers = [("Authorization", authorization)] if authorization is not None else []
    if has_api_key_header:
        headers.append(("x-api-key", SECRET))

    return authorization_rejection(
        parse_authentication(headers), surface=surface, region="us-east-1"
    )


# ---- Accepted ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("surface", "authorization", "has_api_key_header"),
    [
        ("anthropic", f"Bearer {SECRET}", False),
        ("anthropic", f"Bearer {SECRET}", True),
        ("anthropic", None, True),
        ("bedrock_mantle", f"Bearer {SECRET}", False),
        ("bedrock_mantle", signature_version_4_header("us-east-1", "bedrock-mantle"), False),
        ("bedrock_runtime", f"Bearer {SECRET}", False),
        ("bedrock_runtime", signature_version_4_header("us-east-1", "bedrock"), False),
    ],
)
def test_accepted_authentication(
    surface: Surface, authorization: str | None, has_api_key_header: bool
) -> None:
    assert rejection_for(authorization, surface, has_api_key_header=has_api_key_header) is None


# ---- Refused by the Anthropic API ----------------------------------------------------------


@pytest.mark.parametrize(
    ("authorization", "has_api_key_header", "expected_fragment"),
    [
        (None, False, "Missing credentials"),
        ("   ", False, "Missing credentials"),
        (signature_version_4_header("us-east-1", "bedrock-mantle", key=SECRET), False, "SigV4"),
        (signature_version_4_header("us-east-1", "bedrock", key=SECRET), True, "SigV4"),
        (f"Basic {SECRET}", False, "Unsupported Authorization scheme: the Anthropic API"),
        (f"sk-{SECRET}", True, "Unsupported Authorization scheme: the Anthropic API"),
    ],
)
def test_refused_by_the_anthropic_api(
    authorization: str | None, has_api_key_header: bool, expected_fragment: str
) -> None:
    rejection = rejection_for(authorization, "anthropic", has_api_key_header=has_api_key_header)

    assert rejection is not None
    assert (rejection.status, rejection.error_type) == (401, "authentication_error")
    assert expected_fragment in rejection.message
    assert SECRET not in rejection.message


# ---- Refused by Bedrock --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("surface", "authorization", "expected_fragment"),
    [
        ("bedrock_mantle", None, "Missing Authentication Token"),
        ("bedrock_runtime", "   ", "Missing Authentication Token"),
        ("bedrock_mantle", f"Basic {SECRET}", "Unsupported authentication (unrecognised)"),
        (
            "bedrock_runtime",
            f"AWS4-HMAC-SHA256 Credential={SECRET}//us-east-1/bedrock/aws4_request",
            "no valid Credential",
        ),
        (
            "bedrock_runtime",
            signature_version_4_header("eu-west-1", "bedrock", key=SECRET),
            "'eu-west-1'",
        ),
        (
            "bedrock_mantle",
            signature_version_4_header("us-east-1", "bedrock", key=SECRET),
            "expects 'bedrock-mantle'",
        ),
        (
            "bedrock_runtime",
            signature_version_4_header("us-east-1", "bedrock-mantle", key=SECRET),
            "expects 'bedrock'",
        ),
    ],
)
def test_refused_by_bedrock(
    surface: Surface, authorization: str | None, expected_fragment: str
) -> None:
    rejection = rejection_for(authorization, surface)

    assert rejection is not None
    assert (rejection.status, rejection.error_type) == (403, "permission_error")
    assert expected_fragment in rejection.message
    assert SECRET not in rejection.message


@pytest.mark.parametrize("surface", ["bedrock_mantle", "bedrock_runtime"])
def test_an_api_key_header_alone_is_refused_by_bedrock(surface: Surface) -> None:
    rejection = rejection_for(None, surface, has_api_key_header=True)

    assert rejection is not None
    assert rejection.status == 403
    assert "Unsupported authentication (x-api-key)" in rejection.message
    assert SECRET not in rejection.message
