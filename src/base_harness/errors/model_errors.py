"""Errors from model calls, after provider and SDK exceptions are translated.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``ModelError``: the base of this area (code ``model.error``).
- ``ModelAuthenticationError``: HTTP 401/403, or no usable credentials for the model
  provider.
- ``ModelNotFoundError``: HTTP 404, or a model the provider does not offer.
- ``ModelRequestInvalidError``: HTTP 400/422; details carry the API message.
- ``ModelRateLimitError``: HTTP 429.
- ``ModelOverloadedError``: HTTP 529 and other 5xx statuses.
- ``ModelConnectionError``: network failures, timeouts included
  (``details["timed_out"]``).
- ``ModelRefusalError``: ``stop_reason == "refusal"``; details carry the category and
  the explanation. Recoverable by the model.
- ``ModelOutputTruncatedError``: ``stop_reason == "max_tokens"``. Recoverable by the
  model.
- ``ModelContextWindowExceededError``: ``stop_reason == "model_context_window_exceeded"``.
  v1 has no automatic context management (no summarising or trimming of history).
- ``ModelBudgetExceededError``: the next call would exceed the run budget (model calls,
  input or output tokens, or estimated cost).
- ``ModelResponseInvalidError``: a response (or usage data) the library cannot
  interpret, for example an unknown block type in a required position.

Every class and default hint is provider-neutral: they hold for any model provider. The
raisers live in ``base_harness.models`` (``error_translation.py``,
``stop_reason_policy.py`` and the run budget ledger), the model providers and
``base_harness.types``. A provider passes its own ``hint`` at the raise site when it
knows more (which credentials, which quota). Details never carry credentials or headers.

This module does NOT translate SDK or provider exceptions itself.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class ModelError(HarnessError):
    """A model call failed."""

    error_code = ErrorCode.MODEL_ERROR
    default_hint = "Check the model settings and the configuration of the model provider."


# ---- HTTP and transport failures ----


class ModelAuthenticationError(ModelError):
    """The model provider rejected the credentials (401/403), or none were found."""

    error_code = ErrorCode.MODEL_AUTHENTICATION_FAILED
    default_hint = (
        "Check the credentials of the configured model provider; load them from the "
        "environment or the provider's credential store, never from configuration files."
    )


class ModelNotFoundError(ModelError):
    """The model does not exist or is not available (404 or an unknown model identifier)."""

    error_code = ErrorCode.MODEL_NOT_FOUND
    default_hint = "Check `model_identifier` and that your account has access to this model."


class ModelRequestInvalidError(ModelError):
    """The model provider rejected the request parameters (400/422)."""

    error_code = ErrorCode.MODEL_REQUEST_INVALID
    default_hint = "Read the API message in the details and fix the model settings it names."


class ModelRateLimitError(ModelError):
    """The model provider rate-limited the request (429)."""

    error_code = ErrorCode.MODEL_RATE_LIMITED
    default_hint = (
        "Wait and retry, lower the concurrency, or raise the rate limit of your account "
        "with the model provider."
    )


class ModelOverloadedError(ModelError):
    """The model provider is overloaded or failing (529 and other 5xx statuses)."""

    error_code = ErrorCode.MODEL_OVERLOADED
    default_hint = "The model provider is temporarily unavailable; retry later."


class ModelConnectionError(ModelError):
    """The request never got a response (a network failure or a timeout)."""

    error_code = ErrorCode.MODEL_CONNECTION_FAILED
    default_hint = (
        "Check network access to the model provider and its configured endpoint; raise "
        "the timeout when `timed_out` is true."
    )


# ---- Stop reasons (recoverable by the model) ----


class ModelRefusalError(ModelError):
    """The model refused the request (``stop_reason == "refusal"``).

    Details carry the refusal category and explanation when the API gives them.
    """

    error_code = ErrorCode.MODEL_REFUSED
    default_hint = (
        "Rephrase the task, or set `refusal_fallback_model_identifier` to retry once on "
        "another model."
    )
    recoverable_by_model = True


class ModelOutputTruncatedError(ModelError):
    """The model output was cut off at the output token limit (``stop_reason == "max_tokens"``)."""

    error_code = ErrorCode.MODEL_OUTPUT_TRUNCATED
    default_hint = "Raise `max_output_tokens` in the model settings, or ask for a shorter output."
    recoverable_by_model = True


# ---- Context window, budget and response shape ----


class ModelContextWindowExceededError(ModelError):
    """The conversation no longer fits the model's context window.

    v1 has no automatic context management: history is never summarised or trimmed.
    """

    error_code = ErrorCode.MODEL_CONTEXT_WINDOW_EXCEEDED
    default_hint = (
        "Start a new thread, or shorten the inputs (task text, tool outputs, documents); "
        "v1 does not summarise or trim the history automatically."
    )


class ModelBudgetExceededError(ModelError):
    """The next model call would exceed the run budget (calls, tokens or estimated cost)."""

    error_code = ErrorCode.MODEL_BUDGET_EXCEEDED
    default_hint = (
        "Raise the run budget (RunSettings.budget or the default run budget), or lower the "
        "effort and the model call caps."
    )


class ModelResponseInvalidError(ModelError):
    """The model response (or its usage data) has a shape the library cannot interpret."""

    error_code = ErrorCode.MODEL_RESPONSE_INVALID
    default_hint = (
        "Check the model identifier and the installed anthropic SDK version; the details "
        "name the unexpected part of the response."
    )
