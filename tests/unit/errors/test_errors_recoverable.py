"""Unit test pinning the set of catalogue errors that are ``recoverable_by_model``.

Contract under test
-------------------
- Exactly these catalogue classes are recoverable by the model: ``ToolExecutionError``,
  ``ModelOutputTruncatedError`` and ``AgentIterationLimitError``. A recoverable error
  becomes an error tool result; every other error propagates. The set is pinned, so
  adding or removing one is a deliberate, reviewed change.

The catalogue completeness rule is covered in ``test_errors_catalogue.py``.
"""

from base_harness.errors import (
    ERROR_CATALOGUE,
    AgentIterationLimitError,
    HarnessError,
    ModelOutputTruncatedError,
    ToolExecutionError,
)

EXPECTED_RECOVERABLE: set[type[HarnessError]] = {
    ToolExecutionError,
    ModelOutputTruncatedError,
    AgentIterationLimitError,
}


# ---- The recoverable set ----


def test_the_recoverable_set_is_pinned() -> None:
    recoverable = {
        error_type for error_type in ERROR_CATALOGUE.values() if error_type.recoverable_by_model
    }

    assert recoverable == EXPECTED_RECOVERABLE
