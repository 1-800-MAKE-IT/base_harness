"""Unit tests for ``base_harness.errors.base_error.HarnessError``.

Contract under test
-------------------
- ``str(error)`` is ``"[<code>] <message>"``.
- ``render()`` gives ``Error [<code>]: <message>``, then ``Hint: ...`` when a hint exists,
  then one indented ``<name>: <value>`` entry per detail in insertion order; continuation
  lines of a multi-line value are indented further.
- ``details`` is a read-only copy; an explicit hint wins over the class ``default_hint``.
- ``HarnessError`` itself (no ``error_code``) cannot be instantiated, and a member package
  can subclass it with its own ``StrEnum``.
"""

from enum import StrEnum

import pytest

from base_harness.errors import HarnessError, ModelError


class MemberPackageCode(StrEnum):
    HINTLESS = "tests.hintless"


class HintlessError(HarnessError):
    """A member package's own error, without a default hint."""

    error_code = MemberPackageCode.HINTLESS


def test_render_shows_the_hint_and_indented_details_in_insertion_order() -> None:
    error = ModelError(
        "Failed.",
        hint="Rephrase the task.",
        details={"feedback": "line one\nline two\n", "category": "cyber", "empty": ""},
    )

    assert str(error) == "[model.error] Failed."
    assert error.render().splitlines() == [
        "Error [model.error]: Failed.",
        "Hint: Rephrase the task.",
        "  feedback: line one",
        "    line two",
        "  category: cyber",
        "  empty: ",
    ]


def test_hint_falls_back_to_the_class_default() -> None:
    assert ModelError("Failed.").hint == ModelError.default_hint is not None
    assert HintlessError("Broke.").render() == "Error [tests.hintless]: Broke."


def test_details_are_a_read_only_copy() -> None:
    caller_details: dict[str, object] = {"status_code": 500}
    error = ModelError("Failed.", details=caller_details)

    caller_details["status_code"] = 999

    assert error.details == {"status_code": 500}
    with pytest.raises(TypeError):
        error.details["status_code"] = 400  # type: ignore[index]  # proving immutability


def test_harness_error_itself_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError, match="has no error_code"):
        HarnessError("No code.")
