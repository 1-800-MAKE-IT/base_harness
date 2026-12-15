"""Derive a changed copy of a settings model, with every validator run again.

Contract
--------
Public names:
- ``updated_settings(model, changes) -> SettingsT`` (generic over a PEP 695 type
  parameter bound to ``BaseModel``): a new, fully re-validated ``type(model)``.
  - Each key of ``changes`` names a field. When the field's current value is a Pydantic
    model and the change is a mapping, the change applies to that nested model by the
    same rule, field by field.
  - Every other change replaces the field's value wholesale: scalars, ``None``, lists,
    model instances and mappings alike. So a mapping field becomes exactly the given
    mapping (keys can be removed), and passing a model instance replaces a nested model.
  - Fields not named in ``changes`` keep their current values, read from the model's
    attributes (never from a dump), so ``Field(exclude=True)`` fields, secrets and
    custom serializers do not affect the result. Extra values of ``extra="allow"``
    models are kept too.
  - The result is validated against ``type(model)`` through ``validate_settings``; the
    source description in error messages is ``"update of <ModelName>"``.

Errors:
- ``ConfigurationValidationError``: the changed data fails validation (field and model
  validators all run again, unknown keys are rejected). The message names each failing
  field path and never echoes values.

Invariants:
- ``model`` is never changed; the result is a new, fully validated instance.
- This is the only supported way to change settings. ``model_copy(update=...)`` skips
  validation and is banned (an architecture test enforces this).
- Models whose fields use aliases must accept field names (``validate_by_name=True``),
  because the changed data is keyed by field name.

This module does NOT load files or interpolate the environment; ``settings_loading.py``
does that.
"""

from collections.abc import Mapping

from pydantic import BaseModel

from base_harness.config.settings_loading import validate_settings

# ---- Public update ----


def updated_settings[SettingsT: BaseModel](
    model: SettingsT,
    changes: Mapping[str, object],
) -> SettingsT:
    """Return a new, re-validated copy of ``model`` with ``changes`` applied.

    Args:
        model: The settings to start from; it is not changed.
        changes: The values to change, keyed by field name. A mapping under a field that
            holds a nested model changes that model field by field; anything else
            replaces the field's value.

    Raises:
        ConfigurationValidationError: The changed settings are invalid.
    """
    changed_data = _changed_field_values(model, changes)

    return validate_settings(
        changed_data,
        type(model),
        source_description=f"update of {type(model).__name__}",
    )


# ---- Field walk ----


def _changed_field_values(model: BaseModel, changes: Mapping[str, object]) -> dict[str, object]:
    """Return the model's field values, keyed by field name, with ``changes`` applied."""
    field_values: dict[str, object] = {
        field_name: getattr(model, field_name) for field_name in type(model).model_fields
    }

    if model.model_extra is not None:
        field_values.update(model.model_extra)

    for field_name, change in changes.items():
        current_value = field_values.get(field_name)

        if isinstance(current_value, BaseModel) and isinstance(change, Mapping):
            # The nested model is rebuilt as data, so it is validated again with the rest.
            field_values[field_name] = _changed_field_values(current_value, change)
        else:
            field_values[field_name] = change

    return field_values
