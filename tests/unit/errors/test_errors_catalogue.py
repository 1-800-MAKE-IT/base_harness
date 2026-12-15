"""Unit tests for the error catalogue, the error codes and the error class conventions.

Contract under test
-------------------
- Every ``ErrorCode`` member maps to exactly one class, whose ``error_code`` matches.
- Every concrete error class defined in ``base_harness.errors`` is in the catalogue,
  and the package re-exports every catalogue class.
- Codes are dotted and lowercase; member names are the upper-cased values; the code's
  area matches the defining module (``model_errors`` -> ``model.``).
- Every class has a docstring summary and a default hint, sets its own code, never
  overrides ``__init__``, and subclasses its area base.
- The error sources are provider-neutral: no Bedrock, AWS or boto wording anywhere.
- ``ERROR_CATALOGUE`` is read-only and ``describe_error_catalogue`` describes each entry.

Reflection is used here, in tests only, to find every class without trusting the
catalogue that is under test.
"""

import re
from pathlib import Path

import pytest

import base_harness.errors as errors_package
from base_harness.errors import (
    ERROR_CATALOGUE,
    ErrorCatalogueEntry,
    ErrorCode,
    HarnessError,
    ModelConnectionError,
    describe_error_catalogue,
)
from base_harness.errors.error_catalogue import _first_docstring_line as first_docstring_line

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


def test_every_code_maps_to_a_class_with_that_code() -> None:
    assert set(ERROR_CATALOGUE) == set(ErrorCode)

    for error_code, error_type in ERROR_CATALOGUE.items():
        assert error_type.error_code == error_code


def test_every_class_appears_exactly_once() -> None:
    catalogue_classes = list(ERROR_CATALOGUE.values())

    assert len(catalogue_classes) == len(set(catalogue_classes))
    assert set(catalogue_classes) == all_library_error_classes()


def test_package_reexports_every_catalogue_class() -> None:
    for error_type in ERROR_CATALOGUE.values():
        assert error_type.__name__ in errors_package.__all__
        assert getattr(errors_package, error_type.__name__) is error_type


def test_catalogue_is_read_only() -> None:
    with pytest.raises(TypeError):
        ERROR_CATALOGUE[ErrorCode.MODEL_ERROR] = ModelConnectionError  # type: ignore[index]


# ---- Code conventions ----


def test_codes_are_dotted_lowercase_and_named_after_their_value() -> None:
    for error_code in ErrorCode:
        assert re.fullmatch(r"[a-z_]+\.[a-z_]+", error_code.value) is not None
        assert error_code.name == error_code.value.upper().replace(".", "_")


def test_code_area_matches_defining_module() -> None:
    for error_code, error_type in ERROR_CATALOGUE.items():
        module_name = error_type.__module__.rsplit(".", maxsplit=1)[-1]
        area = module_name.removesuffix("_errors")

        assert error_code.value.split(".")[0] == area


# ---- Class conventions ----


def test_every_class_has_summary_and_default_hint() -> None:
    for error_type in ERROR_CATALOGUE.values():
        assert "__doc__" in vars(error_type)
        assert error_type.__doc__ is not None
        assert error_type.__doc__.strip() != ""
        assert error_type.default_hint is not None
        assert error_type.default_hint.strip() != ""


def test_every_class_sets_its_own_code_and_never_overrides_init() -> None:
    for error_type in ERROR_CATALOGUE.values():
        assert "error_code" in vars(error_type)
        assert "__init__" not in vars(error_type)


def test_concrete_classes_subclass_their_area_base() -> None:
    for error_code, error_type in ERROR_CATALOGUE.items():
        area = error_code.value.split(".")[0]
        area_bases = [
            candidate
            for candidate in ERROR_CATALOGUE.values()
            if candidate.__module__ == error_type.__module__ and candidate.__base__ is HarnessError
        ]

        assert len(area_bases) == 1, f"area {area} must have exactly one base"
        assert issubclass(error_type, area_bases[0])


def test_error_sources_are_provider_neutral() -> None:
    # Provider-specific hints come from the providers at the raise site, never from here.
    provider_words = re.compile(r"\b(?:bedrock|aws|amazon|boto3?|botocore)\b", re.IGNORECASE)
    package_folder = Path(errors_package.__file__).parent

    for module_path in sorted(package_folder.glob("*.py")):
        source = module_path.read_text(encoding="utf-8")

        assert provider_words.search(source) is None, module_path.name


# ---- Catalogue description ----


def test_describe_error_catalogue_lists_every_code_in_order() -> None:
    entries = describe_error_catalogue()

    assert [entry.error_code for entry in entries] == list(ErrorCode)
    assert all(isinstance(entry, ErrorCatalogueEntry) for entry in entries)


def test_describe_error_catalogue_entry_contents() -> None:
    entries = {entry.error_code: entry for entry in describe_error_catalogue()}
    entry = entries[ErrorCode.MODEL_CONNECTION_FAILED]

    assert entry.error_type_name == "ModelConnectionError"
    assert entry.default_hint == ModelConnectionError.default_hint
    assert entry.summary == "The request never got a response (a network failure or a timeout)."


def test_describe_uses_only_the_first_docstring_line() -> None:
    entries = {entry.error_code: entry for entry in describe_error_catalogue()}
    entry = entries[ErrorCode.MODEL_REFUSED]

    assert entry.summary == 'The model refused the request (``stop_reason == "refusal"``).'
    assert "\n" not in entry.summary


def test_summary_of_a_class_without_docstring_is_empty() -> None:
    # Docstrings vanish under ``python -OO``; the description must still work.
    class UndocumentedError(ModelConnectionError):
        pass

    UndocumentedError.__doc__ = None

    assert first_docstring_line(UndocumentedError) == ""
