"""Decide whether a request was authenticated the way its surface's real service requires.

Contract
--------
``authorization_rejection(authorization, *, surface, region)`` takes the
credential-free ``ParsedAuthorization`` of ``parse_authentication`` and returns
``None`` when the request would pass, else an ``AuthorizationRejection``
``{status, error_type, message}`` to answer with:
- ``anthropic`` (the Anthropic API answers 401 ``authentication_error``):
  - ``Bearer <token>`` is accepted (the SDK sends API keys and auth tokens that way),
    and so is ``x-api-key`` (as the real API does);
  - no credentials, SigV4 and unrecognised schemes are refused.
- ``bedrock_mantle`` and ``bedrock_runtime`` (Bedrock answers 403 ``permission_error``):
  - ``Bearer <token>`` is accepted (Bedrock API keys, which the SDK sends on both);
  - SigV4 is accepted when its credential scope is well formed, its region equals
    ``region`` and its service is ``bedrock-mantle`` or ``bedrock`` respectively;
  - no credentials, ``x-api-key`` and unrecognised schemes are refused (where the real
    service is unclear, the fake is stricter).

Invariants
----------
- Messages are built from the parsed scheme, region and service only, so they can never
  echo an access key, a signature, a token or an unrecognised raw value.
- The signature itself is not verified; the real ``botocore`` signer computed it.

This module does not parse headers, route requests or produce HTTP replies.
"""

from dataclasses import dataclass
from types import MappingProxyType

from base_harness.testing.authorization_parsing import ParsedAuthorization
from base_harness.testing.claude_surfaces import Surface

ANTHROPIC_SCHEMES = frozenset({"Bearer", "x-api-key"})
SIGNING_SERVICE_BY_BEDROCK_SURFACE = MappingProxyType(
    {
        "bedrock_mantle": "bedrock-mantle",
        "bedrock_runtime": "bedrock",
    }
)


@dataclass(frozen=True, slots=True)
class AuthorizationRejection:
    """The error a real service answers for a request it does not authenticate."""

    status: int
    error_type: str
    message: str


# ---- Decision ---------------------------------------------------------------------------


def authorization_rejection(
    authorization: ParsedAuthorization | None,
    *,
    surface: Surface,
    region: str,
) -> AuthorizationRejection | None:
    """Return why the request's authentication would be refused, or ``None``.

    Args:
        authorization: The parsed credentials, if any.
        surface: Which surface was called.
        region: The AWS region the fake server simulates (Bedrock surfaces only).

    Returns:
        ``None`` when accepted, else the error to answer with.
    """
    if surface == "anthropic":
        return _anthropic_rejection(authorization)

    reason = _bedrock_reason(authorization, surface=surface, region=region)
    if reason is None:
        return None

    return AuthorizationRejection(status=403, error_type="permission_error", message=reason)


# ---- Anthropic API -----------------------------------------------------------------------


def _anthropic_rejection(
    authorization: ParsedAuthorization | None,
) -> AuthorizationRejection | None:
    """Why the Anthropic API would refuse the request, or ``None``."""
    if authorization is not None and authorization.scheme in ANTHROPIC_SCHEMES:
        return None

    if authorization is None:
        reason = "Missing credentials: send an API key as Authorization: Bearer or x-api-key."
    elif authorization.scheme == "AWS4-HMAC-SHA256":
        reason = "The Anthropic API does not accept AWS SigV4 signatures: send a Bearer token."
    else:
        reason = "Unsupported Authorization scheme: the Anthropic API expects Bearer."

    return AuthorizationRejection(status=401, error_type="authentication_error", message=reason)


# ---- Bedrock ------------------------------------------------------------------------------


def _bedrock_reason(
    authorization: ParsedAuthorization | None, *, surface: Surface, region: str
) -> str | None:
    """Why Bedrock would refuse the request, or ``None``."""
    if authorization is None:
        return (
            "Missing Authentication Token: the request has no Authorization header. "
            "Bedrock requires SigV4 signing or a Bedrock API key."
        )

    if authorization.scheme == "Bearer":
        return None

    if authorization.scheme in {"unrecognised", "x-api-key"}:
        return (
            f"Unsupported authentication ({authorization.scheme}): Bedrock expects "
            "AWS4-HMAC-SHA256 or Bearer."
        )

    return _credential_scope_reason(authorization, surface=surface, region=region)


def _credential_scope_reason(
    authorization: ParsedAuthorization, *, surface: Surface, region: str
) -> str | None:
    """Why Bedrock would refuse a SigV4 credential scope, or ``None``."""
    if authorization.signed_region is None or authorization.signed_service is None:
        return "Malformed AWS4-HMAC-SHA256 Authorization header: no valid Credential scope."

    if authorization.signed_region != region:
        return (
            f"Credential should be scoped to a valid region: the request was signed for "
            f"{authorization.signed_region!r} but the fake server simulates {region!r}."
        )

    expected_service = SIGNING_SERVICE_BY_BEDROCK_SURFACE[surface]
    if authorization.signed_service != expected_service:
        return (
            f"Credential should be scoped to the correct service: the request was signed "
            f"for {authorization.signed_service!r} but this endpoint expects "
            f"{expected_service!r}."
        )

    return None
