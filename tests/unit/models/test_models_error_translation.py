"""Unit tests for ``translate_model_error``: the SDK rules in order, and the provider first.

Contract under test (``models/error_translation.py``):
- rules 2-8: each SDK exception becomes its catalogue error, with the message
  ``"<provider_name>: <error>"`` and the details ``{"provider_name": ...}``; one case per
  SDK class the rules name, an ``APIStatusError`` with status 200 (an error event inside
  a stream, rule 5), and a status no rule names (409), which becomes the area base
  ``ModelError`` (rule 8);
- rule 1: the provider's own translation is returned as is (here the Bedrock provider's
  missing-credentials ``RuntimeError``, which no SDK rule would match).
The SDK exceptions are built directly from ``httpx2`` requests and responses; the
providers are the real ones, built with the safety net's fake credentials, and send no
request.
"""

import anthropic
import httpx2
import pytest

from base_harness.errors import (
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelRateLimitError,
    ModelRequestInvalidError,
)
from base_harness.models import translate_model_error
from base_harness.providers import (
    AnthropicProvider,
    AnthropicProviderSettings,
    BedrockProvider,
    BedrockProviderSettings,
)

REQUEST = httpx2.Request("POST", "http://127.0.0.1/v1/messages")

# The exact text of the SDK's RuntimeError (anthropic/lib/aws/_auth.py).
MISSING_AWS_CREDENTIALS_MESSAGE = "Could not resolve AWS credentials from session"


def status_error(error_type: type[anthropic.APIStatusError], status: int) -> Exception:
    response = httpx2.Response(status, request=REQUEST)
    return error_type(f"{status} Simulated.", response=response, body=None)


@pytest.mark.parametrize(
    ("error", "expected_type"),
    [
        (status_error(anthropic.AuthenticationError, 401), ModelAuthenticationError),
        (status_error(anthropic.PermissionDeniedError, 403), ModelAuthenticationError),
        (anthropic.CredentialsError("No credentials file."), ModelAuthenticationError),
        (status_error(anthropic.NotFoundError, 404), ModelNotFoundError),
        (status_error(anthropic.RateLimitError, 429), ModelRateLimitError),
        (status_error(anthropic.InternalServerError, 500), ModelOverloadedError),
        (status_error(anthropic.OverloadedError, 529), ModelOverloadedError),
        (status_error(anthropic.APIStatusError, 200), ModelOverloadedError),
        (status_error(anthropic.BadRequestError, 400), ModelRequestInvalidError),
        (status_error(anthropic.ContentTooLargeError, 413), ModelRequestInvalidError),
        (status_error(anthropic.UnprocessableEntityError, 422), ModelRequestInvalidError),
        (
            status_error(anthropic.RequestHeaderFieldsTooLargeError, 431),
            ModelRequestInvalidError,
        ),
        (anthropic.APIConnectionError(request=REQUEST), ModelConnectionError),
        (anthropic.APITimeoutError(request=REQUEST), ModelConnectionError),
        (status_error(anthropic.RequestTimeoutError, 408), ModelConnectionError),
        (status_error(anthropic.ConflictError, 409), ModelError),
    ],
    ids=[
        "authentication",
        "permission_denied",
        "credentials",
        "not_found",
        "rate_limit",
        "internal_server",
        "overloaded",
        "error_event_in_stream",
        "bad_request",
        "content_too_large",
        "unprocessable_entity",
        "request_header_fields_too_large",
        "connection",
        "timeout",
        "request_timeout",
        "unlisted_status",
    ],
)
async def test_each_sdk_exception_translates_by_its_rule(
    error: Exception, expected_type: type[ModelError]
) -> None:
    async with AnthropicProvider(AnthropicProviderSettings(kind="anthropic")) as provider:
        translated = translate_model_error(error, provider)

    assert type(translated) is expected_type
    assert translated.message == f"anthropic: {error}"
    assert dict(translated.details) == {"provider_name": "anthropic"}


async def test_the_provider_translation_wins() -> None:
    settings = BedrockProviderSettings(
        kind="bedrock", aws_region="us-east-1", model_identifier_prefix="anthropic."
    )
    error = RuntimeError(MISSING_AWS_CREDENTIALS_MESSAGE)

    async with BedrockProvider(settings) as provider:
        translated = translate_model_error(error, provider)

    assert isinstance(translated, ModelAuthenticationError)
    assert translated.message == "No AWS credentials were found to sign the Bedrock request."
    assert translated.details["provider_name"] == "bedrock_mantle"
