"""The shared settings loaders: every configuration is validated by a Pydantic model here.

Contract
--------
Public names (generic over ``SettingsT``, a PEP 695 type parameter bound to ``BaseModel``):
- ``load_settings(path, settings_type, *, overrides=None, environment=None)``: load the
  YAML file, interpolate the environment (default ``os.environ``), deep-merge the
  overrides on top, then validate.
- ``load_packaged_settings(package, resource_path, settings_type, *, overrides=None,
  environment=None)``: the same for a resource read through ``importlib.resources``.
- ``parse_settings_text(text, settings_type, *, source_description, environment=None)``:
  parse YAML text (such as frontmatter), interpolate, then validate.
- ``validate_settings(data, settings_type, *, source_description)``: the shared step.
- ``validate_settings_sequence(items, item_type, *, source_description)``: validate
  every item into a tuple, reporting every failing item's ``[index]``.

Errors: every function raises only ``ConfigurationError`` subclasses, naming the source.
A Pydantic ``ValidationError`` becomes ``ConfigurationValidationError`` whose message
lists each failing field path and its reason, one per line, for example
``- agents[0].model.effort: Input should be 'low' or 'high'``. Paths follow
``validation_paths.py`` (dots, ``[index]``, ``["key"]``, `` (as <label>)`` for union
members; ``<root>`` names the whole document). Details: ``source`` and ``field_paths``
(comma-separated).

Invariant: no message contains an input value, because values may be secrets
interpolated from the environment. Reasons come from ``validation_reasons.py``, and the
``ValidationError`` (whose text includes the inputs) is not chained: the error is raised
``from None``, so tracebacks cannot print it.

This module does NOT import ``yaml``; parsing lives in ``yaml_loading.py``.
"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from pydantic import BaseModel, ValidationError

from base_harness.config.configuration_files import (
    describe_packaged_resource,
    load_packaged_yaml_mapping,
    load_yaml_mapping,
)
from base_harness.config.deep_merge import deep_merge
from base_harness.config.environment_interpolation import interpolate_environment
from base_harness.config.validation_paths import display_path
from base_harness.config.validation_reasons import value_free_reason
from base_harness.config.yaml_loading import parse_yaml_mapping_text
from base_harness.errors import ConfigurationValidationError


@dataclass(frozen=True, slots=True)
class _FieldProblem:
    """One failing field: its display path and Pydantic's reason."""

    field_path: str
    reason: str


# ---- Loaders ----


def load_settings[SettingsT: BaseModel](
    path: Path,
    settings_type: type[SettingsT],
    *,
    overrides: Mapping[str, object] | None = None,
    environment: Mapping[str, str] | None = None,
) -> SettingsT:
    """Load, interpolate, merge and validate the settings in a YAML file."""
    raw_data = load_yaml_mapping(path)

    return _build_settings(raw_data, settings_type, str(path), overrides, environment)


def load_packaged_settings[SettingsT: BaseModel](
    package: str,
    resource_path: str,
    settings_type: type[SettingsT],
    *,
    overrides: Mapping[str, object] | None = None,
    environment: Mapping[str, str] | None = None,
) -> SettingsT:
    """Load, interpolate, merge and validate the settings in a packaged YAML resource."""
    raw_data = load_packaged_yaml_mapping(package, resource_path)
    source = describe_packaged_resource(package, resource_path)

    return _build_settings(raw_data, settings_type, source, overrides, environment)


def parse_settings_text[SettingsT: BaseModel](
    text: str,
    settings_type: type[SettingsT],
    *,
    source_description: str,
    environment: Mapping[str, str] | None = None,
) -> SettingsT:
    """Parse, interpolate and validate settings held in YAML text (such as frontmatter)."""
    raw_data = parse_yaml_mapping_text(text, source_description=source_description)

    return _build_settings(raw_data, settings_type, source_description, None, environment)


def _build_settings[SettingsT: BaseModel](
    raw_data: dict[str, object],
    settings_type: type[SettingsT],
    source: str,
    overrides: Mapping[str, object] | None,
    environment: Mapping[str, str] | None,
) -> SettingsT:
    """Interpolate the environment, merge the overrides, then validate."""
    active_environment = environment if environment is not None else os.environ

    interpolated = interpolate_environment(raw_data, active_environment, source_description=source)
    # Interpolating a dict always returns a dict.
    interpolated_data = cast("dict[str, object]", interpolated)

    merged_data = deep_merge(interpolated_data, overrides if overrides is not None else {})

    return validate_settings(merged_data, settings_type, source_description=source)


# ---- Validation ----


def validate_settings[SettingsT: BaseModel](
    data: Mapping[str, object],
    settings_type: type[SettingsT],
    *,
    source_description: str,
) -> SettingsT:
    """Validate one mapping; raise ``ConfigurationValidationError`` listing every failure."""
    try:
        return settings_type.model_validate(data)
    except ValidationError as error:
        problems = _field_problems(error, settings_type, path_prefix="")

    # Raised outside the except block and from None: the ValidationError's own text
    # includes the input values, so it must not appear in any traceback.
    raise _validation_failure(problems, source_description) from None


def validate_settings_sequence[SettingsT: BaseModel](
    items: Sequence[object],
    item_type: type[SettingsT],
    *,
    source_description: str,
) -> tuple[SettingsT, ...]:
    """Validate every item; one error lists every failing item's problems by ``[index]``."""
    validated_items: list[SettingsT] = []
    problems: list[_FieldProblem] = []

    for index, item in enumerate(items):
        try:
            validated_items.append(item_type.model_validate(item))
        except ValidationError as error:
            problems.extend(_field_problems(error, item_type, path_prefix=f"[{index}]"))

    if problems:
        raise _validation_failure(problems, source_description)

    return tuple(validated_items)


# ---- Error formatting ----


def _field_problems(
    error: ValidationError, validated_type: type[BaseModel], *, path_prefix: str
) -> list[_FieldProblem]:
    """Turn Pydantic's errors into display paths and value-free reasons."""
    problems: list[_FieldProblem] = []

    for error_details in error.errors(include_url=False, include_input=False):
        field_path = display_path(validated_type, error_details["loc"], path_prefix=path_prefix)
        problems.append(
            _FieldProblem(field_path=field_path, reason=value_free_reason(error_details))
        )

    return problems


def _validation_failure(
    problems: Sequence[_FieldProblem], source: str
) -> ConfigurationValidationError:
    """Build one error listing every problem, one per line."""
    problem_lines = [f"- {problem.field_path}: {problem.reason}" for problem in problems]
    field_paths = ", ".join(problem.field_path for problem in problems)

    return ConfigurationValidationError(
        f"Configuration in {source} is invalid:\n" + "\n".join(problem_lines),
        details={"source": source, "field_paths": field_paths},
    )
