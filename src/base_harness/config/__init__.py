"""Configuration: one rigid pipeline from a YAML file to a strict, frozen settings model.

Contract
--------
Rule (from the user): every configuration is validated by a Pydantic model and loaded
through the functions re-exported here. That covers every YAML file in the library,
``graphs`` and ``evals``, and the YAML frontmatter of prompts and skills. Validation at
this edge is rigid and fails fast: nothing is interpolated, merged, coerced or guessed,
and defaults live only on the model fields that declare them.

This package re-exports, from its modules:
- ``settings_base.py``: ``HarnessSettings`` and ``HarnessDataModel`` (strict, frozen,
  ``extra="forbid"``; each default checked once at class creation).
- ``frozen_mapping.py``: ``FrozenMapping`` (the field type for every mapping field in a
  settings or data model), plus ``ImmutableMapping`` (its read-only runtime value,
  defined in ``base_harness.types.immutable_mapping``).
- ``settings_loading.py``: ``load_settings(path, settings_type)`` (read UTF-8, strict
  YAML, mapping root, JSON-compatible data, strict JSON-mode validation) and
  ``validate_settings(data, settings_type, *, source_description)`` (the same rule for
  data that is already parsed). Both are generic over a PEP 695 type parameter bound to
  ``BaseModel``, so there is no importable ``SettingsT``.
- ``configuration_files.py``: ``read_configuration_file``,
  ``read_packaged_configuration`` (``importlib.resources``, wheel-safe) and
  ``describe_packaged_resource``.
- ``yaml_loading.py``: ``parse_yaml_mapping`` (the strict loader; the only YAML parsing
  in the codebase), for YAML text that is not a file, such as a packaged document or
  frontmatter.
- ``settings_updates.py``: ``updated_settings``, the only supported way to change
  settings: it replaces top-level fields and re-validates (``model_copy(update=...)``
  is banned because it skips validation).

Every function here raises only ``ConfigurationError`` subclasses. No other module may
import ``yaml`` or validate raw configuration data itself. Validators inside settings
models raise ``ValueError`` only (never a ``HarnessError``), and their messages state
the rule, never the input value; the errors built here never contain input values
either.

This package does NOT define any concrete settings: each package owns its own models.
"""

from base_harness.config.configuration_files import (
    describe_packaged_resource,
    read_configuration_file,
    read_packaged_configuration,
)
from base_harness.config.frozen_mapping import FrozenMapping
from base_harness.config.settings_base import HarnessDataModel, HarnessSettings
from base_harness.config.settings_loading import load_settings, validate_settings
from base_harness.config.settings_updates import updated_settings
from base_harness.config.yaml_loading import parse_yaml_mapping
from base_harness.types.immutable_mapping import ImmutableMapping

__all__ = [
    "FrozenMapping",
    "HarnessDataModel",
    "HarnessSettings",
    "ImmutableMapping",
    "describe_packaged_resource",
    "load_settings",
    "parse_yaml_mapping",
    "read_configuration_file",
    "read_packaged_configuration",
    "updated_settings",
    "validate_settings",
]
