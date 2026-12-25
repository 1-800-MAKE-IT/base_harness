"""Unit tests for the completeness of the error catalogue (``error_catalogue.py``).

Contract under test
-------------------
- Every ``ErrorCode`` member maps to exactly one class in ``ERROR_CATALOGUE``, and that
  class's ``error_code`` equals the member.
- Every concrete error class defined in ``base_harness.errors`` appears in the catalogue
  exactly once.

- The code strings are pinned.

Reflection is used here, in the test only, to find every class without trusting the
catalogue that is under test.
"""

from base_harness.errors import ERROR_CATALOGUE, ErrorCode, HarnessError

# Public identifiers: logs, events and dashboards hold them, so a change breaks readers.
STABLE_CODES = [
    "configuration.invalid",
    "prompt.error",
    "prompt.not_found",
    "prompt.render_failed",
    "prompt.manifest_invalid",
    "skill.error",
    "skill.not_found",
    "skill.format_invalid",
    "tool.error",
    "tool.not_registered",
    "tool.duplicate",
    "tool.execution_failed",
    "model.error",
    "model.authentication_failed",
    "model.not_found",
    "model.request_invalid",
    "model.rate_limited",
    "model.overloaded",
    "model.connection_failed",
    "model.refused",
    "model.output_truncated",
    "model.response_invalid",
    "model.budget_exceeded",
    "model.context_window_exceeded",
    "agent.error",
    "agent.iteration_limit_exceeded",
]

# ---- Helpers ----


def all_library_error_classes() -> set[type[HarnessError]]:
    """Return every ``HarnessError`` subclass defined inside ``base_harness.errors``."""
    found: set[type[HarnessError]] = set()
    pending: list[type[HarnessError]] = [HarnessError]

    while pending:
        current = pending.pop()

        for subclass in current.__subclasses__():
            pending.append(subclass)

            if subclass.__module__.startswith("base_harness.errors."):
                found.add(subclass)

    return found


# ---- Catalogue completeness ----


def test_the_catalogue_is_complete() -> None:
    assert set(ERROR_CATALOGUE) == set(ErrorCode)

    for error_code, error_type in ERROR_CATALOGUE.items():
        assert error_type.error_code == error_code

    assert set(ERROR_CATALOGUE.values()) == all_library_error_classes()


def test_the_codes_are_stable() -> None:
    assert list(ErrorCode) == STABLE_CODES
