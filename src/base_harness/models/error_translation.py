"""SDK and provider exceptions of a model call, translated once into catalogue errors.

Contract
--------
Public name:
- ``translate_model_error(error: Exception, provider: ModelProvider) -> HarnessError | None``
  checks in this order:
  1. ``provider.translate_provider_error(error)``, returned as is when it is an error;
  2. ``anthropic.AuthenticationError``, ``PermissionDeniedError`` or ``CredentialsError``
     (a credential source that cannot be read) -> ``ModelAuthenticationError``;
  3. ``NotFoundError`` -> ``ModelNotFoundError``;
  4. ``RateLimitError`` -> ``ModelRateLimitError``;
  5. ``InternalServerError``, which includes ``OverloadedError`` (status >= 500), or any
     ``APIStatusError`` with a status below 400 (an ``error`` event inside a stream that
     began with HTTP 200, for example a mid-reply ``overloaded_error``) ->
     ``ModelOverloadedError``;
  6. ``BadRequestError``, ``ContentTooLargeError`` (413), ``UnprocessableEntityError``
     (422) or ``RequestHeaderFieldsTooLargeError`` (431) -> ``ModelRequestInvalidError``
     (the request is wrong);
  7. ``APIConnectionError`` (which includes ``APITimeoutError``) or
     ``RequestTimeoutError`` (408) -> ``ModelConnectionError``;
  8. any other ``APIStatusError`` (for example 402, 409, 412, 499) -> the area base
     ``ModelError``: an unclassified API error, not an invalid response;
  9. anything else -> ``None``, and the caller re-raises the original.
  Rules 2-8 build the error with the message ``f"{provider.provider_name}: {error}"``,
  the class's default hint and the details ``{"provider_name": provider.provider_name}``.

Inputs and outputs: ``ClaudeModelClient.call`` passes every ``Exception`` of its stream
step here; it raises the result ``from`` the original, or re-raises the original when
the result is ``None``.

Invariants:
- It takes ``Exception``, never ``BaseException``: cancellation is never translated.
- The SDK raises subclasses of these classes for specific error codes, so ``isinstance``
  keeps every such subclass under its status rule.

This module does NOT retry (the SDK does), log or raise.
"""

from http import HTTPStatus

from anthropic import (
    APIConnectionError,
    APIStatusError,
    AuthenticationError,
    BadRequestError,
    ContentTooLargeError,
    CredentialsError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
    RequestHeaderFieldsTooLargeError,
    RequestTimeoutError,
    UnprocessableEntityError,
)

from base_harness.errors import (
    HarnessError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelRateLimitError,
    ModelRequestInvalidError,
)
from base_harness.providers import ModelProvider

# ---- Anthropic rules 2-8, in check order ----

_ANTHROPIC_ERROR_RULES: tuple[tuple[tuple[type[Exception], ...], type[ModelError]], ...] = (
    ((AuthenticationError, PermissionDeniedError, CredentialsError), ModelAuthenticationError),
    ((NotFoundError,), ModelNotFoundError),
    ((RateLimitError,), ModelRateLimitError),
    ((InternalServerError,), ModelOverloadedError),
    (
        (
            BadRequestError,
            ContentTooLargeError,
            UnprocessableEntityError,
            RequestHeaderFieldsTooLargeError,
        ),
        ModelRequestInvalidError,
    ),
    ((APIConnectionError, RequestTimeoutError), ModelConnectionError),
    ((APIStatusError,), ModelError),
)


# ---- Translation ----


def translate_model_error(error: Exception, provider: ModelProvider) -> HarnessError | None:
    """Return the catalogue error for ``error``, or ``None`` when it is not a model error."""
    # ---- 1. The provider's own machinery ----
    provider_error = provider.translate_provider_error(error)

    if provider_error is not None:
        return provider_error

    # ---- 2-8. Anthropic exceptions: the first rule whose classes match ----
    harness_error_type: type[ModelError] | None = None

    for anthropic_error_types, rule_error_type in _ANTHROPIC_ERROR_RULES:
        if isinstance(error, anthropic_error_types):
            harness_error_type = rule_error_type
            break

    # Rule 5 also takes an error event inside a stream that began with HTTP 200: an
    # APIStatusError below 400, which only rule 8's class can have matched above.
    if isinstance(error, APIStatusError) and error.status_code < HTTPStatus.BAD_REQUEST:
        harness_error_type = ModelOverloadedError

    # ---- 9. Not a model error: the caller re-raises the original ----
    if harness_error_type is None:
        return None

    return harness_error_type(
        f"{provider.provider_name}: {error}",
        details={"provider_name": provider.provider_name},
    )
