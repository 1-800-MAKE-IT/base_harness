"""Derive a changed copy of a settings model by replacing top-level fields, then re-validate.

Contract
--------
Public names:
- ``updated_settings(model, changes) -> SettingsT`` (generic over a PEP 695 type
  parameter bound to ``BaseModel``): a new, fully re-validated ``type(model)``.
  - Each key of ``changes`` names a top-level field, and its value **replaces** that
    field wholesale. There is no deep merge: a nested model or a mapping field becomes
    exactly the given value.
  - Changes are data, like a configuration file: JSON-compatible values in the forms
    strict JSON validation accepts (``"high"`` or ``EffortLevel.HIGH`` for an enum, a
    list or tuple for a tuple field, a string for a ``Path``, a mapping for a nested
    model).
  - Fields not named keep their current values, taken from
    ``model.model_dump(mode="json")`` restricted to the declared fields. Strict JSON
    validation reads every such dump back losslessly, as long as the model neither
    excludes fields from dumps nor uses a lossy custom serializer (settings models do
    neither).
  - The result is validated against ``type(model)`` through ``validate_settings``
    (strict JSON mode; every field and model validator runs again). The source
    description in error messages is ``"update of <ModelName>"``.

Errors (``ConfigurationError`` subclasses; messages never echo values):
- ``ConfigurationValidationError``: a key of ``changes`` is not a field of the model
  (listed one per line, before anything is validated), or the changed data fails
  validation.
- ``ConfigurationParseError``: a change is not JSON-compatible (a ``Path``, a model
  instance, a set...).

Invariants:
- ``model`` is never changed.
- This is the only supported way to change settings. ``model_copy(update=...)`` skips
  validation and is banned (an architecture test enforces this).
- Models whose fields use aliases must accept field names (``validate_by_name=True``),
  because the data is keyed by field name.

This module does NOT load files; ``settings_loading.py`` does.
"""

from collections.abc import Mapping

from pydantic import BaseModel

from base_harness.config.settings_loading import validate_settings
from base_harness.errors import ConfigurationValidationError


def updated_settings[SettingsT: BaseModel](
    model: SettingsT,
    changes: Mapping[str, object],
) -> SettingsT:
    """Return a new, re-validated copy of ``model`` with top-level fields replaced.

    Args:
        model: The settings to start from; it is not changed.
        changes: Replacement values keyed by top-level field name.

    Raises:
        ConfigurationValidationError: A key is not a field, or the result is invalid.
        ConfigurationParseError: A replacement value is not JSON-compatible.
    """
    model_type = type(model)
    source = f"update of {model_type.__name__}"
    field_names = set(model_type.model_fields)

    unknown_names = [name for name in changes if name not in field_names]
    if unknown_names:
        problem_lines = [
            f"- {name}: not a field of {model_type.__name__}" for name in unknown_names
        ]
        raise ConfigurationValidationError(
            f"Configuration in {source} is invalid:\n" + "\n".join(problem_lines),
            details={"source": source, "field_paths": ", ".join(unknown_names)},
        )

    current_data = model.model_dump(mode="json", include=field_names)

    return validate_settings({**current_data, **changes}, model_type, source_description=source)
