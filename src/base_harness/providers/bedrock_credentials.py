"""AWS credentials for the Bedrock provider: the open-time preflight and the error translation.

Contract
--------
Internal to ``providers`` (not re-exported); ``bedrock_provider.py`` uses it. Public
names:
- ``BEDROCK_CREDENTIALS_HINT``: the provider-specific hint for credential problems.
- ``MISSING_CREDENTIALS_RUNTIME_MESSAGE``: the exact text of the SDK's
  ``RuntimeError("Could not resolve AWS credentials from session")``
  (``anthropic/lib/aws/_auth.py``, verified against anthropic 2.20.0).
- ``preflight_bedrock_credentials(*, bearer_key, aws_profile, aws_region) -> None``,
  where ``bearer_key`` is the built client's ``api_key`` (set exactly when the SDK will
  send a bearer key instead of signing with SigV4):
  - a bearer key that is set but empty (or only whitespace) raises
    ``ModelAuthenticationError``; any other bearer key passes;
  - without a bearer key it builds a **fresh**
    ``boto3.Session(profile_name=aws_profile, region_name=aws_region)``, requires
    ``get_credentials()`` to return credentials, and calls
    ``get_frozen_credentials()`` on them, so deferred credentials (assume-role, SSO,
    web identity) are fetched now and fail at open, not at the first request. **Any**
    exception while doing so, and missing credentials, raise
    ``ModelAuthenticationError``.
  It never uses the SDK's process-cached session, and it may block (files, credential
  endpoints, STS), so call it in a worker thread.
- ``translate_bedrock_error(error: Exception) -> ModelAuthenticationError | None``:
  ``ModelAuthenticationError`` for a botocore ``ClientError`` or ``BotoCoreError`` (the
  SDK calls botocore only to resolve credentials and sign requests, so at request time
  these can only come from credential resolution; its eventstream parser errors are
  neither) and for the SDK's missing-credentials ``RuntimeError``, identified by its
  exact type and message. Every other exception returns ``None``.

Errors are value-free: they name the exception type (and, for a ``ClientError``, its
AWS error code) and carry the hint, never third-party text, which may quote
``credential_process`` output or other secrets. Preflight failures are raised without
chaining the original exception. Details carry ``provider_name="bedrock"``.

This module does NOT construct SDK clients or decide whether SigV4 is used (the
provider passes the built client's ``api_key``).
"""

import re

import boto3  # type: ignore[import-untyped]  # boto3 ships no type information
from botocore.exceptions import (  # type: ignore[import-untyped]  # untyped
    BotoCoreError,
    ClientError,
)

from base_harness.errors import ModelAuthenticationError

BEDROCK_PROVIDER_NAME = "bedrock"
BEDROCK_CREDENTIALS_HINT = (
    "Configure the AWS credential chain (environment variables, the shared credentials "
    "file, SSO or an instance role), or check that aws_profile names an existing profile; "
    "or set AWS_BEARER_TOKEN_BEDROCK to use a Bedrock API key."
)
EMPTY_BEARER_KEY_HINT = (
    "AWS_BEARER_TOKEN_BEDROCK (or, on Mantle, ANTHROPIC_AWS_API_KEY) is set but empty: "
    "set it to a Bedrock API key, or unset it to sign with the AWS credential chain."
)
MISSING_CREDENTIALS_RUNTIME_MESSAGE = "Could not resolve AWS credentials from session"

# An AWS error code is an identifier such as AccessDenied; anything else is not shown.
_AWS_ERROR_CODE_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")


# ---- Open-time preflight ----


def preflight_bedrock_credentials(
    *, bearer_key: str | None, aws_profile: str | None, aws_region: str
) -> None:
    """Raise ``ModelAuthenticationError`` unless the client has usable credentials.

    Args:
        bearer_key: The built client's ``api_key``; ``None`` means it signs with SigV4.
        aws_profile: The AWS profile, or ``None`` for the default credential chain.
        aws_region: The AWS region of the provider.
    """
    if bearer_key is not None:
        if not bearer_key.strip():
            raise ModelAuthenticationError(
                "The Bedrock API key variable is set but empty.",
                hint=EMPTY_BEARER_KEY_HINT,
                details={"provider_name": BEDROCK_PROVIDER_NAME},
            )

        return

    credentials_found = False
    failure_type_name: str | None = None

    try:
        session = boto3.Session(profile_name=aws_profile, region_name=aws_region)
        credentials = session.get_credentials()

        if credentials is not None:
            # Deferred credentials (assume-role, SSO, web identity) are fetched only here.
            credentials.get_frozen_credentials()
            credentials_found = True
    except Exception as error:
        failure_type_name = type(error).__name__

    # Raised outside the except block: the original exception (whose text or attributes
    # may hold credential_process output) is neither shown nor chained.
    if failure_type_name is not None:
        raise _authentication_error(
            f"Resolving AWS credentials for Amazon Bedrock failed ({failure_type_name}).",
            failure_type_name,
        )

    if not credentials_found:
        raise _authentication_error(
            "No AWS credentials were found for Amazon Bedrock (SigV4 signing needs them).",
            None,
        )


# ---- Request-time translation ----


def translate_bedrock_error(error: Exception) -> ModelAuthenticationError | None:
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
        )

    if isinstance(error, BotoCoreError):
        failure_type_name = type(error).__name__
        return _authentication_error(
            f"Resolving AWS credentials to sign the Bedrock request failed ({failure_type_name}).",
            failure_type_name,
        )

    # Exact type and message: any other RuntimeError is a bug and must propagate.
    if type(error) is RuntimeError and str(error) == MISSING_CREDENTIALS_RUNTIME_MESSAGE:
        return _authentication_error(
            "No AWS credentials were found to sign the Bedrock request.", "RuntimeError"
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


def _authentication_error(message: str, failure_type_name: str | None) -> ModelAuthenticationError:
    """Build a value-free Bedrock credential error with the provider-specific hint."""
    details: dict[str, object] = {"provider_name": BEDROCK_PROVIDER_NAME}
    if failure_type_name is not None:
        details["failure_type"] = failure_type_name

    return ModelAuthenticationError(message, hint=BEDROCK_CREDENTIALS_HINT, details=details)
