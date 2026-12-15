"""Unit tests for copying and pickling ``HarnessError`` instances (``__reduce__``).

Contract under test
-------------------
- ``copy.copy``, ``copy.deepcopy`` and ``pickle`` round trips keep the class, the
  message, ``args``, the hint (explicit, default fallback, or ``None``) and the details.
- Restored details are still a read-only mapping; ``deepcopy`` detaches nested values.
- Other instance attributes, such as notes added with ``add_note()``, survive too.
- A member package's subclass with its own ``StrEnum`` pickles when the class is
  importable (defined at module level).

Import-order safety of the errors package is covered in ``test_errors_import_order.py``.
"""

import copy
import pickle
from collections.abc import Callable
from enum import StrEnum

import pytest

from base_harness.errors import (
    ConfigurationFileNotFoundError,
    HarnessError,
    ModelError,
    ToolExecutionError,
)

# ---- Helpers ----


class MemberPackageCode(StrEnum):
    """A member package's own code enum (module level, so pickle can find it)."""

    HINTLESS = "member.hintless"


class MemberPackageHintlessError(HarnessError):
    """A member package's error without a default hint (module level for pickle)."""

    error_code = MemberPackageCode.HINTLESS


def pickle_round_trip(error: HarnessError) -> HarnessError:
    """Return the error after a pickle dump and load at the highest protocol."""
    restored: HarnessError = pickle.loads(pickle.dumps(error, pickle.HIGHEST_PROTOCOL))
    return restored


ROUND_TRIPS: list[Callable[[HarnessError], HarnessError]] = [
    copy.copy,
    copy.deepcopy,
    pickle_round_trip,
]


def assert_same_error(restored: HarnessError, original: HarnessError) -> None:
    """Assert that ``restored`` is an independent, equal-looking copy of ``original``."""
    assert restored is not original
    assert type(restored) is type(original)
    assert restored.message == original.message
    assert restored.args == original.args
    assert restored.hint == original.hint
    assert dict(restored.details) == dict(original.details)
    assert restored.render() == original.render()


# ---- Round trips ----


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_round_trip_keeps_class_message_hint_and_details(
    round_trip: Callable[[HarnessError], HarnessError],
) -> None:
    error = ToolExecutionError(
        "The tool failed.",
        hint="Retry with smaller input.",
        details={"tool_name": "search", "attempt": 2},
    )

    restored = round_trip(error)

    assert_same_error(restored, error)
    assert restored.recoverable_by_model is True


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_round_trip_keeps_the_default_hint(
    round_trip: Callable[[HarnessError], HarnessError],
) -> None:
    error = ConfigurationFileNotFoundError("Missing settings.yaml.")

    restored = round_trip(error)

    assert_same_error(restored, error)
    assert restored.hint == ConfigurationFileNotFoundError.default_hint


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_member_package_error_without_hint_round_trips(
    round_trip: Callable[[HarnessError], HarnessError],
) -> None:
    error = MemberPackageHintlessError("Member failed.")

    restored = round_trip(error)

    assert_same_error(restored, error)
    assert restored.hint is None
    assert str(restored) == "[member.hintless] Member failed."


@pytest.mark.parametrize("round_trip", ROUND_TRIPS)
def test_restored_details_stay_read_only(
    round_trip: Callable[[HarnessError], HarnessError],
) -> None:
    restored = round_trip(ModelError("Failed.", details={"status_code": 500}))

    with pytest.raises(TypeError):
        restored.details["status_code"] = 400  # type: ignore[index]  # proving immutability


@pytest.mark.parametrize("round_trip", [copy.deepcopy, pickle_round_trip])
def test_notes_survive_round_trip(
    round_trip: Callable[[HarnessError], HarnessError],
) -> None:
    error = ModelError("Failed.")
    error.add_note("while calling the planner")

    restored = round_trip(error)

    assert restored.__notes__ == ["while calling the planner"]


def test_deepcopy_detaches_nested_detail_values() -> None:
    error = ModelError("Failed.", details={"attempts": [1, 2]})

    copied = copy.deepcopy(error)

    assert copied.details["attempts"] == [1, 2]
    assert copied.details["attempts"] is not error.details["attempts"]
