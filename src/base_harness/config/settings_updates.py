"""Derive a changed copy of a settings model by replacing top-level fields, then re-validate.

Contract
--------
Public names:
- ``updated_settings(model, changes) -> SettingsT`` (generic over a PEP 695 type
  parameter bound to ``BaseModel``): a new, fully re-validated ``type(model)``.
  - Each key of ``changes`` names a top-level field, and its value **replaces** that
    field wholesale. There is no deep merge: a nested model or a mapping field becomes
    exactly the given value.
  - Changes may be ordinary typed Python values or their JSON forms. Each is first
    serialised with ``pydantic_core.to_jsonable_python`` (lossless: a ``Path`` becomes
    its string, an enum member its value, a tuple a list, a model or a frozen mapping a
    dict), then validated in strict JSON mode like a configuration file. So
    ``EffortLevel.HIGH`` and ``"high"`` both work, while ``"3"`` or ``3.0`` for an int
    still fail.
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
- ``ConfigurationParseError``: a change cannot be serialised (an arbitrary object) or
  is not JSON-compatible after serialisation (an infinite number).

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
from pydantic_core import to_jsonable_python

from base_harness.config.settings_loading import validate_settings
from base_harness.errors import ConfigurationParseError, ConfigurationValidationError

_SERIALISATION_HINT = (
    "Pass plain values, enum members, tuples, lists, mappings, Paths or models; other "
    "objects cannot become settings data."
)

# ---- Public update ----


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
        ConfigurationParseError: A replacement value cannot become JSON data.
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
    changed_data = _jsonable_changes(changes, source)

    return validate_settings(
        {**current_data, **changed_data}, model_type, source_description=source
    )


# ---- Serialising the changes ----


def _jsonable_changes(changes: Mapping[str, object], source: str) -> dict[str, object]:
    """Serialise each change losslessly to JSON data; name the field that cannot be."""
    jsonable: dict[str, object] = {}

    for field_name, value in changes.items():
        try:
            jsonable[field_name] = to_jsonable_python(value, fallback=_mapping_as_dict)
        except (TypeError, ValueError) as error:  # PydanticSerializationError is a ValueError
            raise ConfigurationParseError(
                f"Configuration in {source} is not JSON-compatible data: {field_name} "
                "holds a value that cannot be serialised.",
                hint=_SERIALISATION_HINT,
                details={"source": source, "field_path": field_name},
            ) from error

    return jsonable


def _mapping_as_dict(value: object) -> object:
    """Serialisation fallback: a frozen mapping is a JSON object; anything else fails."""
    if isinstance(value, Mapping):
        return dict(value)

    raise TypeError(f"cannot serialise a value of type {type(value).__name__}")
