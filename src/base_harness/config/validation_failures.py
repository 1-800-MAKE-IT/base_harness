"""Turn Pydantic validation errors into one value-free ``ConfigurationValidationError``.

Contract
--------
Internal to ``base_harness.config`` (not re-exported). Users: ``settings_loading.py``
(``validate_settings``), ``settings_updates.py`` (``updated_settings``) and
``default_checks.py`` (the class-creation check of field defaults), so every
configuration failure in the library reads the same way.

Public names:
- ``FieldProblem(field_path, reason)``: one failing field, already rendered.
- ``field_problems(error, root_type, *, location_prefix=()) -> list[FieldProblem]``: one
  problem per Pydantic error, with the path rendered by ``validation_paths.display_path``
  (``location_prefix`` is prepended to each error location, for errors raised while
  validating a single field of ``root_type``) and the reason by
  ``validation_reasons.value_free_reason``.
- ``validation_failure(problems, source) -> ConfigurationValidationError``: message
  ``Configuration in <source> is invalid:`` followed by one ``- <field path>: <reason>``
  line per problem; details ``source`` and ``field_paths`` (comma-separated).

Invariant: no message contains an input value. Callers raise the result outside their
``except ValidationError`` block and ``from None``, because the ``ValidationError``'s own
text includes the inputs and must not appear in any traceback.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from base_harness.config.validation_paths import display_path
from base_harness.config.validation_reasons import value_free_reason
from base_harness.errors import ConfigurationValidationError


@dataclass(frozen=True, slots=True)
class FieldProblem:
    """One failing field: its display path and its value-free reason."""

    field_path: str
    reason: str


def field_problems(
    error: ValidationError,
    root_type: type[BaseModel],
    *,
    location_prefix: tuple[str, ...] = (),
) -> list[FieldProblem]:
    """Turn Pydantic's errors into display paths and value-free reasons."""
    return [
        FieldProblem(
            field_path=display_path(root_type, (*location_prefix, *error_details["loc"])),
            reason=value_free_reason(error_details),
        )
        for error_details in error.errors(include_url=False, include_input=False)
    ]


def validation_failure(
    problems: Sequence[FieldProblem], source: str
) -> ConfigurationValidationError:
    """Build one error listing every problem, one per line."""
    problem_lines = [f"- {problem.field_path}: {problem.reason}" for problem in problems]
    field_paths = ", ".join(problem.field_path for problem in problems)

    return ConfigurationValidationError(
        f"Configuration in {source} is invalid:\n" + "\n".join(problem_lines),
        details={"source": source, "field_paths": field_paths},
    )
