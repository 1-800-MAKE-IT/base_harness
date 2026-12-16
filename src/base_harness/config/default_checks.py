"""Check every field default of a settings or data model once, when its class is complete.

Contract
--------
Internal to ``base_harness.config`` (not re-exported). ``HarnessSettings`` and
``HarnessDataModel`` call it from ``__pydantic_on_complete__``, which Pydantic runs once
per class as soon as its fields are fully resolved: at class creation, or, for a model
with forward references, when it is rebuilt.

Public name:
- ``require_valid_defaults(model_type) -> None``: for each field with a default (a
  ``default`` value, or a ``default_factory`` that takes no arguments, called once
  here), validate the default against the field's annotation and constraints in strict
  Python mode, and require validation to return it unchanged (same type, equal value).
  - So a default is written as the exact value the field stores:
    ``EffortLevel.LOW``, not ``"low"``; ``()``, not ``[]``; ``1.0``, not ``1`` for a
    float; ``ImmutableMapping()``, not ``{}``, for a ``FrozenMapping`` field (a raw dict
    default would be stored as a mutable dict; this case has its own reason).
  - Defaults are never re-validated per input (``validate_default`` stays off), so this
    one check is what keeps a default consistent with its field in every validation
    mode. A ``Path`` default is valid here and is used as is by the file pipeline.
  - Not covered: ``@field_validator`` functions (only the annotation and ``Field``
    constraints are applied) and factories that take the validated data.

Errors: ``ConfigurationValidationError`` naming the class (``the defaults of
<module>.<qualified name>``) and listing every bad default as ``- <field path>: <reason>``,
without values (``validation_failures.py``). It is raised while the class statement (or
``model_rebuild``) runs, so a bad default fails at import.
"""

from pydantic import BaseModel, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from base_harness.config.validation_failures import (
    FieldProblem,
    field_problems,
    validation_failure,
)
from base_harness.config.validation_paths import display_path
from base_harness.types.immutable_mapping import ImmutableMapping

_NOT_STORED_FORM_REASON = (
    "The default is not written as the value the field stores (validation would change "
    "it); write it in the stored type, such as 1.0 for a float or a tuple for a sequence"
)
_RAW_MAPPING_DEFAULT_REASON = (
    "A mapping default must be an ImmutableMapping, such as ImmutableMapping() for an "
    "empty one: defaults are stored as written, so a dict would stay mutable"
)


def require_valid_defaults(model_type: type[BaseModel]) -> None:
    """Raise if any field default of ``model_type`` is not a valid, stored-form value."""
    problems: list[FieldProblem] = []

    for field_name, field_info in model_type.model_fields.items():
        if not _has_checkable_default(field_info):
            continue

        default = field_info.get_default(call_default_factory=True)
        adapter: TypeAdapter[object] = TypeAdapter(field_info.rebuild_annotation())

        try:
            validated = adapter.validate_python(default, strict=True)
        except ValidationError as error:
            problems.extend(field_problems(error, model_type, location_prefix=(field_name,)))
            continue

        if not _is_stored_form(default, validated):
            field_path = display_path(model_type, (field_name,))
            problems.append(FieldProblem(field_path, _not_stored_form_reason(validated)))

    if problems:
        source = f"the defaults of {model_type.__module__}.{model_type.__qualname__}"
        raise validation_failure(problems, source)


# ---- Helpers ----


def _has_checkable_default(field_info: FieldInfo) -> bool:
    """A plain default, or a factory that takes no arguments; required fields have none."""
    if field_info.default_factory is not None:
        return not field_info.default_factory_takes_validated_data

    return field_info.default is not PydanticUndefined


def _not_stored_form_reason(validated: object) -> str:
    """A mapping field gets its own reason: the raw-dict default is the common mistake."""
    if isinstance(validated, ImmutableMapping):
        return _RAW_MAPPING_DEFAULT_REASON

    return _NOT_STORED_FORM_REASON


def _is_stored_form(default: object, validated: object) -> bool:
    """Validation returned the default itself, or an equal value of the same type."""
    if validated is default:
        return True

    return type(validated) is type(default) and validated == default
