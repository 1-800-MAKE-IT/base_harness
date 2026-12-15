"""Errors raised while producing validated structured output through ``emit_output``.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``StructuredOutputError``: the base of this area (code ``structured_output.error``).
- ``StructuredOutputAttemptsExhaustedError``: the model failed to produce a valid output
  within ``max_attempts``. The raiser puts the last validation feedback in ``details``.
  It is ``recoverable_by_model``: a supervisor can retry the delegation.
- ``OutputModelError``: the output Pydantic model cannot be turned into a tool schema.

The raisers live in ``base_harness.structured_output`` and ``base_harness.agents``.

This module does NOT validate outputs or build schemas.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class StructuredOutputError(HarnessError):
    """Structured output could not be produced."""

    error_code = ErrorCode.STRUCTURED_OUTPUT_ERROR
    default_hint = "Check the output model and the emit_output feedback in the trace log."


# ---- Output attempts and output models ----


class StructuredOutputAttemptsExhaustedError(StructuredOutputError):
    """The model failed to produce a valid output within ``max_attempts``.

    Details include the last validation feedback the model received.
    """

    error_code = ErrorCode.STRUCTURED_OUTPUT_ATTEMPTS_EXHAUSTED
    recoverable_by_model = True
    default_hint = (
        "Read the last validation feedback in the details; simplify the output model, "
        "clarify the prompt, or raise `max_attempts`."
    )


class OutputModelError(StructuredOutputError):
    """The output Pydantic model cannot be turned into a tool schema."""

    error_code = ErrorCode.STRUCTURED_OUTPUT_OUTPUT_MODEL_INVALID
    default_hint = (
        "Use a Pydantic model whose fields all have a JSON schema "
        "(no arbitrary types or callables)."
    )
