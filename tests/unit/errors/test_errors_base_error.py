"""Unit tests for ``base_harness.errors.base_error.HarnessError`` and ``ErrorRecord``.

Contract under test
-------------------
- ``str(error)`` is ``"[<code>] <message>"``.
- ``render()`` gives ``Error [<code>]: <message>``, then ``Hint: ...`` when a hint
  exists, then one indented ``<name>: <value>`` entry per detail in insertion order
  (not sorted); continuation lines of a multi-line value are indented further.
- ``to_record()`` returns ``{error_code, error_type, message, hint, details}`` with
  every detail value stringified.
- ``details`` is a read-only copy; the hint falls back to the class ``default_hint`` and
  an explicit hint wins.
- ``HarnessError`` itself (no ``error_code``) cannot be instantiated.
- A member package can subclass ``HarnessError`` with its own ``StrEnum``.

These tests do not cover the catalogue (see ``test_errors_catalogue.py``).
"""

from enum import StrEnum

import pytest

from base_harness.errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    HarnessError,
    ModelError,
    ModelRefusalError,
)

# ---- Helpers ----


class StrEnumForTests(StrEnum):
    """A member package's own code enum, as allowed by the contract."""

    HINTLESS = "tests.hintless"
    MEMBER_FAILURE = "tests.member_failure"


# ---- String forms ----


def test_str_shows_code_and_message() -> None:
    error = ConfigurationFileNotFoundError("Configuration file not found: settings.yaml")

    assert (
        str(error) == "[configuration.file_not_found] Configuration file not found: settings.yaml"
    )


def test_render_with_hint_and_details_in_insertion_order() -> None:
    # The detail names are deliberately not in alphabetical order.
    error = ModelRefusalError(
        "The model refused the request.",
        hint="Rephrase the task.",
        details={"explanation": "not allowed", "category": "cyber"},
    )

    expected = (
        "Error [model.refused]: The model refused the request.\n"
        "Hint: Rephrase the task.\n"
        "  explanation: not allowed\n"
        "  category: cyber"
    )
    assert error.render() == expected


def test_render_indents_continuation_lines_of_multi_line_details() -> None:
    error = ModelError("Failed.", details={"feedback": "line one\nline two\n", "empty": ""})

    assert error.render().splitlines() == [
        "Error [model.error]: Failed.",
        f"Hint: {ModelError.default_hint}",
        "  feedback: line one",
        "    line two",
        "  empty: ",
    ]


def test_render_without_hint_or_details_is_one_line() -> None:
    class HintlessError(HarnessError):
        """An error without a default hint, used only by this test."""

        error_code = StrEnumForTests.HINTLESS

    error = HintlessError("Something broke.")

    assert error.hint is None
    assert error.render() == "Error [tests.hintless]: Something broke."


# ---- Records ----


def test_to_record_stringifies_details() -> None:
    error = ConfigurationError("Bad value.", hint="Fix it.", details={"line": 3, "path": None})

    record = error.to_record()

    assert record == {
        "error_code": "configuration.invalid",
        "error_type": "ConfigurationError",
        "message": "Bad value.",
        "hint": "Fix it.",
        "details": {"line": "3", "path": "None"},
    }
    assert type(record["error_code"]) is str


# ---- Details and hints ----


def test_details_are_read_only() -> None:
    error = ModelError("Failed.", details={"status_code": 500})

    with pytest.raises(TypeError):
        error.details["status_code"] = 400  # type: ignore[index]  # proving immutability


def test_details_are_copied_from_the_caller_mapping() -> None:
    caller_details: dict[str, object] = {"status_code": 500}
    error = ModelError("Failed.", details=caller_details)

    caller_details["status_code"] = 999
    caller_details["added"] = True

    assert dict(error.details) == {"status_code": 500}


def test_missing_details_give_an_empty_mapping() -> None:
    error = ModelError("Failed.")

    assert dict(error.details) == {}


def test_hint_falls_back_to_default_hint() -> None:
    error = ConfigurationFileNotFoundError("Missing.")

    assert error.hint == ConfigurationFileNotFoundError.default_hint
    assert error.hint is not None


def test_explicit_hint_overrides_default_hint() -> None:
    error = ConfigurationFileNotFoundError("Missing.", hint="Use --config.")

    assert error.hint == "Use --config."


def test_message_attribute_and_args_hold_the_message() -> None:
    error = ModelError("Failed.")

    assert error.message == "Failed."
    assert error.args == ("Failed.",)


# ---- Abstract base and member-package subclasses ----


def test_harness_error_itself_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError, match="has no error_code"):
        HarnessError("No code.")


def test_member_package_subclass_with_its_own_enum() -> None:
    class MemberPackageError(HarnessError):
        """A member package's own error, used only by this test."""

        error_code = StrEnumForTests.MEMBER_FAILURE
        default_hint = "Member hint."

    error = MemberPackageError("Member failed.")

    assert str(error) == "[tests.member_failure] Member failed."
    assert error.to_record()["hint"] == "Member hint."


def test_area_base_catches_its_subclasses() -> None:
    with pytest.raises(ModelError) as caught:
        raise ModelRefusalError("Refused.")

    assert isinstance(caught.value, HarnessError)
