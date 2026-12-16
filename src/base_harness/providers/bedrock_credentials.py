"""AWS credentials for the Bedrock provider: the open-time preflight and the error translation.

Contract
--------
Internal to ``providers`` (not re-exported); ``bedrock_provider.py`` uses it. Public
names:
- ``BEDROCK_CREDENTIALS_HINT``: the provider-specific hint for credential problems.
- ``SDK_MISSING_CREDENTIALS_MESSAGE``: the exact text of the SDK's
  ``RuntimeError("Could not resolve AWS credentials from session")``
  (``anthropic/lib/aws/_auth.py``, verified against anthropic 2.20.0).
- ``require_aws_credentials(*, aws_profile, aws_region) -> None``: the SigV4
  preflight. It builds a **fresh**
  ``boto3.Session(profile_name=aws_profile, region_name=aws_region)`` and requires
  ``get_credentials()`` to return credentials. It raises ``ModelAuthenticationError``
  when there are none, or when the session raises a ``BotoCoreError`` (for example
  ``ProfileNotFound``). It never uses the SDK's process-cached session, and it may
  block (botocore reads files and may ask a credential endpoint), so call it in a
  worker thread.
- ``translate_bedrock_error(error: Exception) -> ModelAuthenticationError | None``:
  ``ModelAuthenticationError`` for a botocore ``BotoCoreError`` (the SDK uses botocore
  only to resolve credentials and sign requests; its eventstream parser errors are not
  ``BotoCoreError``s) and for the SDK's missing-credentials ``RuntimeError``,
  identified by its exact type and message. Every other exception, including any other
  ``RuntimeError``, returns ``None`` so real bugs still propagate.

Errors carry ``provider_name="bedrock"`` in their details. Messages name the botocore
error class and its text (profile names and variable names, never credential values).

This module does NOT construct SDK clients or decide whether SigV4 is used (the
provider reads that from the constructed client).
"""

import boto3  # type: ignore[import-untyped]  # boto3 ships no type information
from botocore.exceptions import BotoCoreError  # type: ignore[import-untyped]  # untyped

from base_harness.errors import ModelAuthenticationError

BEDROCK_PROVIDER_NAME = "bedrock"
BEDROCK_CREDENTIALS_HINT = (
    "Configure the AWS credential chain (environment variables, the shared credentials "
    "file, SSO or an instance role), or check that aws_profile names an existing profile; "
    "or set AWS_BEARER_TOKEN_BEDROCK to use a Bedrock API key."
)
SDK_MISSING_CREDENTIALS_MESSAGE = "Could not resolve AWS credentials from session"


# ---- Open-time preflight ----


def require_aws_credentials(*, aws_profile: str | None, aws_region: str) -> None:
    """Raise ``ModelAuthenticationError`` unless a fresh boto3 session finds AWS credentials.

    Args:
        aws_profile: The AWS profile, or ``None`` for the default credential chain.
        aws_region: The AWS region of the provider.
    """
    try:
        session = boto3.Session(profile_name=aws_profile, region_name=aws_region)
        credentials = session.get_credentials()
    except BotoCoreError as error:
        raise _authentication_error(
            f"The AWS credential chain failed: {type(error).__name__}: {error}"
        ) from error

    if credentials is None:
        raise _authentication_error(
            "No AWS credentials were found for Amazon Bedrock (SigV4 signing needs them)."
        )


# ---- Request-time translation ----


def translate_bedrock_error(error: Exception) -> ModelAuthenticationError | None:
    """Translate a botocore credential error or the SDK's missing-credentials error.

    Returns:
        ``ModelAuthenticationError`` for those two; ``None`` for anything else.
    """
    if isinstance(error, BotoCoreError):
        return _authentication_error(
            f"AWS credentials could not be resolved to sign the Bedrock request: "
            f"{type(error).__name__}: {error}"
        )

    # Exact type and message: any other RuntimeError is a bug and must propagate.
    if type(error) is RuntimeError and str(error) == SDK_MISSING_CREDENTIALS_MESSAGE:
        return _authentication_error("No AWS credentials were found to sign the Bedrock request.")

    return None


def _authentication_error(message: str) -> ModelAuthenticationError:
    """Build a Bedrock credential error with the provider-specific hint."""
    return ModelAuthenticationError(
        message,
        hint=BEDROCK_CREDENTIALS_HINT,
        details={"provider_name": BEDROCK_PROVIDER_NAME},
    )
