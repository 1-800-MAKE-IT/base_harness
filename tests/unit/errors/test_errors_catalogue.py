"""Unit test for the completeness of the error catalogue (``error_catalogue.py``).

Contract under test
-------------------
- Every ``ErrorCode`` member maps to exactly one class in ``ERROR_CATALOGUE``, and that
  class's ``error_code`` equals the member.
- Every concrete error class defined in ``base_harness.errors`` appears in the catalogue
  exactly once.

Reflection is used here, in the test only, to find every class without trusting the
catalogue that is under test.
"""

from base_harness.errors import ERROR_CATALOGUE, ErrorCode, HarnessError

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

    catalogue_classes = list(ERROR_CATALOGUE.values())

    assert len(catalogue_classes) == len(set(catalogue_classes))
    assert set(catalogue_classes) == all_library_error_classes()
