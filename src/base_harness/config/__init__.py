"""Configuration: load and crash, from YAML to a strict, frozen settings model (L3).

Contract
--------
Rule (from the user): every configuration is validated by a Pydantic model and loaded
through the functions re-exported here. Loading is not fault tolerant: ``yaml.safe_load``,
then strict Pydantic JSON-mode validation, and a wrong config raises the raw exception
(``FileNotFoundError``, ``yaml.YAMLError``, ``TypeError`` or
``pydantic.ValidationError``). Nothing is interpolated, merged, coerced or reworded, and
defaults live only on the model fields that declare them.

This package re-exports, from its modules:
- ``settings_base.py``: ``HarnessSettings`` and ``HarnessDataModel`` (strict, frozen,
  ``extra="forbid"``).
- ``frozen_mapping.py``: ``FrozenMapping`` (the field type for every mapping field in a
  settings or data model), plus ``ImmutableMapping`` (its read-only runtime value,
  defined in ``base_harness.types.immutable_mapping``).
- ``settings_loading.py``: ``validate_settings(data, settings_type)``,
  ``validate_yaml_text(text, settings_type)``, ``load_settings(path, settings_type)``
  and ``load_packaged_settings(package, resource_name, settings_type)``.

No other module may import ``yaml`` or validate raw configuration data itself.

This package does NOT define any concrete settings: each package owns its own models.
"""

from base_harness.config.frozen_mapping import FrozenMapping
from base_harness.config.settings_base import HarnessDataModel, HarnessSettings
from base_harness.config.settings_loading import (
    load_packaged_settings,
    load_settings,
    validate_settings,
    validate_yaml_text,
)
from base_harness.types.immutable_mapping import ImmutableMapping

__all__ = [
    "FrozenMapping",
    "HarnessDataModel",
    "HarnessSettings",
    "ImmutableMapping",
    "load_packaged_settings",
    "load_settings",
    "validate_settings",
    "validate_yaml_text",
]
