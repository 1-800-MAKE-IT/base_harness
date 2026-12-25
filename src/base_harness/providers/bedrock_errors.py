"""AWS credential errors of the Bedrock provider: the request-time translation.

Contract
--------
Internal to ``providers`` (not re-exported); ``bedrock_provider.py`` uses it. Public
names:
- ``BEDROCK_CREDENTIALS_HINT``: the provider-specific hint for credential problems.
- ``MISSING_CREDENTIALS_RUNTIME_MESSAGE``: the exact text of the SDK's
  ``RuntimeError("Could not resolve AWS credentials from session")``
  (``anthropic/lib/aws/_auth.py``).
- ``translate_bedrock_error(error, *, provider_name) -> ModelAuthenticationError | None``:
  ``ModelAuthenticationError`` for a botocore ``ClientError`` or ``BotoCoreError`` (the
  SDK calls botocore only to resolve credentials and sign requests, so at request time
  these can only come from credential resolution; its eventstream parser errors are
  neither) and for the SDK's missing-credentials ``RuntimeError``, identified by its
  exact type and message. Every other exception returns ``None``.

Errors are value-free: they name the exception type (and, for a ``ClientError``, its
AWS error code) and carry the hint, never third-party text, which may quote
``credential_process`` output or other secrets. Details carry the given
``provider_name`` (``bedrock_mantle`` or ``bedrock_runtime``).

This module does NOT construct SDK clients or check credentials ahead of a request.
"""

import re

from botocore.exceptions import (  # type: ignore[import-untyped]  # untyped
    BotoCoreError,
    ClientError,
)

from base_harness.errors import ModelAuthenticationError

BEDROCK_CREDENTIALS_HINT = (
    "Configure the AWS credential chain (environment variables, the shared credentials "
    "file, SSO or an instance role), or check that aws_profile names an existing profile. "
    "To use a Bedrock API key, set AWS_BEARER_TOKEN_BEDROCK and leave aws_profile out."
)
MISSING_CREDENTIALS_RUNTIME_MESSAGE = "Could not resolve AWS credentials from session"

# An AWS error code is an identifier such as AccessDenied; anything else is not shown.
_AWS_ERROR_CODE_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


# ---- Request-time translation ----


def translate_bedrock_error(
    error: Exception, *, provider_name: str
) -> ModelAuthenticationError | None:
    """Translate botocore credential errors and the SDK's missing-credentials error.

    Returns:
        ``ModelAuthenticationError`` for those; ``None`` for anything else.
    """
    if isinstance(error, ClientError):
        error_code = _aws_error_code(error)
        return _authentication_error(
            f"Resolving AWS credentials to sign the Bedrock request failed "
            f"(ClientError {error_code}).",
            "ClientError",
            provider_name,
        )

    if isinstance(error, BotoCoreError):
        failure_type_name = type(error).__name__
        return _authentication_error(
            f"Resolving AWS credentials to sign the Bedrock request failed ({failure_type_name}).",
            failure_type_name,
            provider_name,
        )

    # Exact type and message: any other RuntimeError is a bug and must propagate.
    if type(error) is RuntimeError and str(error) == MISSING_CREDENTIALS_RUNTIME_MESSAGE:
        return _authentication_error(
            "No AWS credentials were found to sign the Bedrock request.",
            "RuntimeError",
            provider_name,
        )

    return None


# ---- Helpers ----


def _aws_error_code(error: Exception) -> str:
    """The AWS error code of a ``ClientError`` when it looks like an identifier."""
    response = getattr(error, "response", None)
    error_fields = response.get("Error") if isinstance(response, dict) else None
    error_code = error_fields.get("Code") if isinstance(error_fields, dict) else None

    if isinstance(error_code, str) and _AWS_ERROR_CODE_PATTERN.fullmatch(error_code):
        return error_code

    return "unrecognised"


def _authentication_error(
    message: str, failure_type_name: str, provider_name: str
) -> ModelAuthenticationError:
    """Build a value-free Bedrock credential error with the provider-specific hint."""
    details: dict[str, object] = {
        "provider_name": provider_name,
        "failure_type": failure_type_name,
    }

    return ModelAuthenticationError(message, hint=BEDROCK_CREDENTIALS_HINT, details=details)
