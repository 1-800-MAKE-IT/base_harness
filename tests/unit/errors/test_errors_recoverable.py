"""Unit tests for ``recoverable_by_model`` and the budget and context-window model errors.

Contract under test
-------------------
- ``HarnessError.recoverable_by_model`` defaults to False.
- Exactly these catalogue classes are recoverable by the model: ``ToolExecutionError``,
  ``ToolTimeoutError``, ``ToolFailureLimitExceededError``,
  ``StructuredOutputAttemptsExhaustedError``, ``AgentIterationLimitError``,
  ``ModelRefusalError`` and ``ModelOutputTruncatedError``. The set is pinned, so adding
  or removing one is a deliberate, reviewed change.
- ``describe_error_catalogue`` reports each class's flag.
- ``ModelBudgetExceededError`` (``model.budget_exceeded``) and
  ``ModelContextWindowExceededError`` (``model.context_window_exceeded``) exist, are
  model errors, are not recoverable, and carry actionable hints.
- A subclass that inherits a concrete class's code (a member package's refinement) is
  instantiable and keeps the code, hint and ``recoverable_by_model``.

The catalogue completeness rules are covered in ``test_errors_catalogue.py``.
"""

from base_harness.errors import (
    ERROR_CATALOGUE,
    AgentIterationLimitError,
    ErrorCode,
    HarnessError,
    ModelBudgetExceededError,
    ModelContextWindowExceededError,
    ModelError,
    ModelOutputTruncatedError,
    ModelRefusalError,
    StructuredOutputAttemptsExhaustedError,
    ToolExecutionError,
    ToolFailureLimitExceededError,
    ToolTimeoutError,
    describe_error_catalogue,
)

EXPECTED_RECOVERABLE: set[type[HarnessError]] = {
    ToolExecutionError,
    ToolTimeoutError,
    ToolFailureLimitExceededError,
    StructuredOutputAttemptsExhaustedError,
    AgentIterationLimitError,
    ModelRefusalError,
    ModelOutputTruncatedError,
}


# ---- The recoverable set ----


def test_default_is_not_recoverable() -> None:
    assert HarnessError.recoverable_by_model is False


def test_exact_recoverable_set_is_pinned() -> None:
    recoverable = {
        error_type for error_type in ERROR_CATALOGUE.values() if error_type.recoverable_by_model
    }

    assert recoverable == EXPECTED_RECOVERABLE


def test_recoverable_flag_is_a_real_bool_on_every_class() -> None:
    for error_type in ERROR_CATALOGUE.values():
        assert type(error_type.recoverable_by_model) is bool


def test_catalogue_description_reports_the_flag() -> None:
    entries = {entry.error_code: entry for entry in describe_error_catalogue()}

    assert entries[ErrorCode.MODEL_REFUSED].recoverable_by_model is True
    assert entries[ErrorCode.MODEL_AUTHENTICATION_FAILED].recoverable_by_model is False

    for entry in entries.values():
        assert entry.recoverable_by_model == ERROR_CATALOGUE[entry.error_code].recoverable_by_model


# ---- Budget and context window errors ----


def test_budget_exceeded_error() -> None:
    error = ModelBudgetExceededError("Run budget of 200 model calls reached.")

    assert isinstance(error, ModelError)
    assert ModelBudgetExceededError.error_code == "model.budget_exceeded"
    assert ERROR_CATALOGUE[ErrorCode.MODEL_BUDGET_EXCEEDED] is ModelBudgetExceededError
    assert error.recoverable_by_model is False
    assert error.hint is not None
    assert "budget" in error.hint
    assert "effort" in error.hint


def test_context_window_exceeded_error() -> None:
    error = ModelContextWindowExceededError("The conversation exceeds the context window.")

    assert isinstance(error, ModelError)
    assert ModelContextWindowExceededError.error_code == "model.context_window_exceeded"
    assert (
        ERROR_CATALOGUE[ErrorCode.MODEL_CONTEXT_WINDOW_EXCEEDED] is ModelContextWindowExceededError
    )
    assert error.recoverable_by_model is False
    assert error.hint is not None
    assert "new thread" in error.hint


# ---- Inherited codes (member packages) ----


class MemberPackageToolError(ToolExecutionError):
    """A member package's refinement that inherits its code, hint and flag."""


def test_subclass_inheriting_a_code_is_instantiable_and_keeps_its_behaviour() -> None:
    error = MemberPackageToolError("Member tool failed.")

    assert error.error_code is ErrorCode.TOOL_EXECUTION_FAILED
    assert error.hint == ToolExecutionError.default_hint
    assert error.recoverable_by_model is True
    assert str(error) == "[tool.execution_failed] Member tool failed."
