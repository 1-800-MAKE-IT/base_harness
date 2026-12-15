"""The one parser of request credentials, shared by the journal and the authentication check.

Contract
--------
- ``AuthorizationScheme``: ``"AWS4-HMAC-SHA256"``, ``"Bearer"``, ``"x-api-key"`` or
  ``"unrecognised"``.
- ``ParsedAuthorization``: frozen dataclass ``{scheme, signed_date, signed_region,
  signed_service}``. The three scope fields are set only for a SigV4 header whose
  ``Credential=<key>/<date>/<region>/<service>/aws4_request`` scope is well formed
  (five non-empty parts, terminator ``aws4_request``); otherwise they are ``None``.
- ``parse_authorization(value) -> ParsedAuthorization | None``: ``None`` for a missing
  or blank value. The scheme is the first whitespace-separated token when it is exactly
  ``AWS4-HMAC-SHA256``, or exactly ``Bearer`` followed by a token; anything else
  (a raw key without a scheme, ``AWS4-HMAC-SHA256,Credential=...``, ``Basic ...``) is
  ``"unrecognised"``.
- ``parse_authentication(headers) -> ParsedAuthorization | None``: parses the first
  ``Authorization`` header of raw ``(name, value)`` pairs (names matched
  case-insensitively); when there is none (or it is blank), a non-blank
  ``x-api-key`` header gives ``scheme="x-api-key"`` (how other clients send Anthropic
  API keys; the SDK itself sends ``Authorization: Bearer``); neither gives ``None``.

Invariants
----------
- Credential material never leaves this module: the access key id, the signature, the
  bearer token, the API key and any unrecognised value are dropped. Only the scheme name and, for
  SigV4, the date, region and service of the credential scope (all public) are kept.

This module does not decide whether a request is accepted (``request_authorization``).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

type AuthorizationScheme = Literal["AWS4-HMAC-SHA256", "Bearer", "x-api-key", "unrecognised"]

SIGNATURE_VERSION_4_SCHEME = "AWS4-HMAC-SHA256"
BEARER_SCHEME = "Bearer"
API_KEY_HEADER_NAME = "x-api-key"
CREDENTIAL_PARAMETER_PREFIX = "Credential="
CREDENTIAL_SCOPE_PART_COUNT = 5
CREDENTIAL_SCOPE_TERMINATOR = "aws4_request"


# ---- Parsed value ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParsedAuthorization:
    """What the fake server may know about an ``Authorization`` header."""

    scheme: AuthorizationScheme
    signed_date: str | None = None
    signed_region: str | None = None
    signed_service: str | None = None


# ---- Parsing --------------------------------------------------------------------------


def parse_authentication(headers: Iterable[tuple[str, str]]) -> ParsedAuthorization | None:
    """Parse the credentials a request carries, keeping no credential material.

    Args:
        headers: The raw ``(name, value)`` header pairs.

    Returns:
        The parsed first ``Authorization`` header, else the ``x-api-key`` scheme when
        that header is present and not blank, else ``None``.
    """
    header_pairs = tuple(headers)

    parsed = parse_authorization(_first_header(header_pairs, "authorization"))
    if parsed is not None:
        return parsed

    api_key = _first_header(header_pairs, API_KEY_HEADER_NAME)
    if api_key is not None and api_key.strip():
        return ParsedAuthorization(scheme="x-api-key")

    return None


def _first_header(headers: tuple[tuple[str, str], ...], lowercase_name: str) -> str | None:
    """The first value of the header ``lowercase_name``, matched case-insensitively."""
    return next((value for name, value in headers if name.lower() == lowercase_name), None)


def parse_authorization(value: str | None) -> ParsedAuthorization | None:
    """Parse an ``Authorization`` value, keeping no credential material.

    Args:
        value: The raw header value, if any.

    Returns:
        ``None`` for a missing or blank value, else the parsed, credential-free view.
    """
    if value is None or not value.strip():
        return None

    tokens = value.split(maxsplit=1)
    scheme_token = tokens[0]
    parameters = tokens[1] if len(tokens) > 1 else ""

    if scheme_token == BEARER_SCHEME and parameters.strip():
        return ParsedAuthorization(scheme="Bearer")

    if scheme_token != SIGNATURE_VERSION_4_SCHEME:
        return ParsedAuthorization(scheme="unrecognised")

    scope = _credential_scope(parameters)
    if scope is None:
        return ParsedAuthorization(scheme="AWS4-HMAC-SHA256")

    return ParsedAuthorization(
        scheme="AWS4-HMAC-SHA256",
        signed_date=scope[1],
        signed_region=scope[2],
        signed_service=scope[3],
    )


# ---- Credential scope -----------------------------------------------------------------


def _credential_scope(parameters: str) -> tuple[str, ...] | None:
    """The five parts of ``Credential=key/date/region/service/aws4_request``, if valid."""
    for parameter in parameters.split(","):
        stripped_parameter = parameter.strip()

        if not stripped_parameter.startswith(CREDENTIAL_PARAMETER_PREFIX):
            continue

        parts = tuple(stripped_parameter.removeprefix(CREDENTIAL_PARAMETER_PREFIX).split("/"))

        is_well_formed = (
            len(parts) == CREDENTIAL_SCOPE_PART_COUNT
            and all(parts)
            and parts[-1] == CREDENTIAL_SCOPE_TERMINATOR
        )

        return parts if is_well_formed else None

    return None
