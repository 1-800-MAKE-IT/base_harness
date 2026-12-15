"""Configuration: YAML loading, environment interpolation, deep merge and the settings base.

Contract
--------
Rule (from the user): every configuration is validated by a Pydantic model and loaded
through the shared loader functions re-exported here. That covers every YAML file in
the library, ``graphs`` and ``evals``, the YAML frontmatter of prompts and skills, and
the eval suite and dataset files.

This package re-exports, from its modules:
- ``settings_base.py``: ``HarnessSettings`` and ``HarnessDataModel`` (frozen,
  ``extra="forbid"``, defaults validated).
- ``frozen_mapping.py``: ``FrozenMapping`` (the field type for every mapping field in a
  settings or data model), plus ``ImmutableMapping`` (its read-only runtime value,
  defined in ``base_harness.types.immutable_mapping``).
- ``settings_loading.py``: ``load_settings``, ``load_packaged_settings``,
  ``parse_settings_text``, ``validate_settings`` and ``validate_settings_sequence``
  (generic over a PEP 695 type parameter bound to ``BaseModel``, so there is no
  importable ``SettingsT``).
- ``settings_updates.py``: ``updated_settings``, the only supported way to change
  settings (``model_copy(update=...)`` is banned because it skips validation).
- ``configuration_files.py``: ``load_yaml_mapping`` and ``load_packaged_yaml_mapping``.
- ``yaml_loading.py``: ``parse_yaml_mapping_text`` and ``parse_yaml_sequence_text`` (the
  strict loader; the only YAML parsing in the codebase).
- ``environment_interpolation.py``: ``interpolate_environment``.
- ``deep_merge.py``: ``deep_merge``.

Every function here raises only ``ConfigurationError`` subclasses. No other module may
import ``yaml`` or call ``model_validate`` on raw configuration data. Validators inside
settings models raise ``ValueError`` only (never a ``HarnessError``), and their messages
state the rule, never the input value (a value may be a secret from the environment);
the loaders turn the failures into ``ConfigurationValidationError``, whose messages
never contain input values either.

This package does NOT define any concrete settings: each package owns its own models.
"""

from base_harness.config.configuration_files import load_packaged_yaml_mapping, load_yaml_mapping
from base_harness.config.deep_merge import deep_merge
from base_harness.config.environment_interpolation import interpolate_environment
from base_harness.config.frozen_mapping import FrozenMapping
from base_harness.config.settings_base import HarnessDataModel, HarnessSettings
from base_harness.config.settings_loading import (
    load_packaged_settings,
    load_settings,
    parse_settings_text,
    validate_settings,
    validate_settings_sequence,
)
from base_harness.config.settings_updates import updated_settings
from base_harness.config.yaml_loading import parse_yaml_mapping_text, parse_yaml_sequence_text
from base_harness.types.immutable_mapping import ImmutableMapping

__all__ = [
    "FrozenMapping",
    "HarnessDataModel",
    "HarnessSettings",
    "ImmutableMapping",
    "deep_merge",
    "interpolate_environment",
    "load_packaged_settings",
    "load_packaged_yaml_mapping",
    "load_settings",
    "load_yaml_mapping",
    "parse_settings_text",
    "parse_yaml_mapping_text",
    "parse_yaml_sequence_text",
    "updated_settings",
    "validate_settings",
    "validate_settings_sequence",
]
