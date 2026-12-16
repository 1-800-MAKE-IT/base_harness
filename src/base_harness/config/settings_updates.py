"""Derive a changed copy of a settings model by replacing top-level fields, then re-validate.

Contract
--------
Public names:
- ``updated_settings(model, changes) -> SettingsT`` (generic over a PEP 695 type
  parameter bound to ``BaseModel``): a new, fully re-validated ``type(model)``.
  - Each key of ``changes`` names a top-level field, and its value **replaces** that
    field wholesale. There is no deep merge: a nested model or a mapping field becomes
    exactly the given value.
  - Fields not named keep their current values, read from the model's attributes
    (never from a dump, so excluded fields, secrets and non-finite floats survive).
  - ``{current attribute values, **changes}`` is validated against ``type(model)`` with
    ``model_validate(..., strict=True)``: strict Python mode, with no conversion of any
    kind. Changes must be exact types: enum members, tuples, ``Path``s, model
    instances, a ``dict`` or an ``ImmutableMapping`` for a mapping field. ``"high"``
    for an enum, a list for a tuple and ``"3"`` for an int are rejected. Every field and
    model validator runs again. Callers holding JSON data use ``validate_settings``.

Errors (``ConfigurationValidationError`` only; messages never echo values; source
description ``"update of <ModelName>"``):
- a key of ``changes`` that is not a field of the model (listed one per line, before
  anything is validated);
- a change that fails validation, reported exactly as ``validate_settings`` reports
  failures (``validation_failures.py``).

Invariants:
- ``model`` is never changed.
- This is the only supported way to change settings. ``model_copy(update=...)`` skips
  validation and is banned (an architecture test enforces this).
- Models whose fields use aliases must accept field names (``validate_by_name=True``),
  because the data is keyed by field name.

This module does NOT load files; ``settings_loading.py`` does.
"""

from collections.abc import Mapping

from pydantic import BaseModel, ValidationError

from base_harness.config.validation_failures import (
    FieldProblem,
    field_problems,
    validation_failure,
)

# ---- Public update ----


def updated_settings[SettingsT: BaseModel](
    model: SettingsT,
    changes: Mapping[str, object],
) -> SettingsT:
    """Return a new, re-validated copy of ``model`` with top-level fields replaced.

    Args:
        model: The settings to start from; it is not changed.
        changes: Replacement values of exact types, keyed by top-level field name.

    Raises:
        ConfigurationValidationError: A key is not a field, or the result is invalid.
    """
    model_type = type(model)
    source = f"update of {model_type.__name__}"
    field_names = model_type.model_fields.keys()

    unknown_names = [name for name in changes if name not in field_names]
    if unknown_names:
        raise validation_failure(
            [FieldProblem(name, f"not a field of {model_type.__name__}") for name in unknown_names],
            source,
        )

    current_values = {field_name: getattr(model, field_name) for field_name in field_names}

    try:
        return model_type.model_validate({**current_values, **changes}, strict=True)
    except ValidationError as error:
        problems = field_problems(error, model_type)

    # Raised outside the except block and from None: the ValidationError's own text
    # includes the input values, so it must not appear in any traceback.
    raise validation_failure(problems, source) from None
