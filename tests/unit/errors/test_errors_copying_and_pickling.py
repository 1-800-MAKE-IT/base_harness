"""Unit tests for copying and pickling ``HarnessError`` instances (``__reduce__``).

Contract under test
-------------------
- ``copy.copy``, ``copy.deepcopy`` and ``pickle`` keep the class, message, hint and
  details, and the restored details are still read-only.
- Other instance attributes, such as notes added with ``add_note()``, survive a deep copy
  and a pickle.
"""

import copy
import pickle
from collections.abc import Callable

import pytest

from base_harness.errors import HarnessError, ToolExecutionError


def pickled(error: HarnessError) -> HarnessError:
    """Return the error after a pickle dump and load."""
    restored: HarnessError = pickle.loads(pickle.dumps(error))
    return restored


@pytest.mark.parametrize("round_trip", [copy.copy, copy.deepcopy, pickled])
def test_round_trips_keep_everything(round_trip: Callable[[HarnessError], HarnessError]) -> None:
    error = ToolExecutionError("Failed.", hint="Retry.", details={"attempts": [1, 2]})

    restored = round_trip(error)

    assert type(restored) is ToolExecutionError
    assert restored.args == ("Failed.",)
    assert restored.render() == error.render()
    with pytest.raises(TypeError):
        restored.details["attempts"] = []  # type: ignore[index]  # proving immutability


@pytest.mark.parametrize("round_trip", [copy.deepcopy, pickled])
def test_notes_survive(round_trip: Callable[[HarnessError], HarnessError]) -> None:
    error = ToolExecutionError("Failed.")
    error.add_note("while calling the planner")

    assert round_trip(error).__notes__ == ["while calling the planner"]
