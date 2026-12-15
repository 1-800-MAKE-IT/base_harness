"""The frozen Pydantic base classes for every settings model and boundary data model.

Contract
--------
Public names:
- ``HarnessSettings(BaseModel)``: the base of every settings model in the library and
  the workspace members. ``model_config = ConfigDict(frozen=True, extra="forbid",
  validate_default=True)``. It has no fields.
- ``HarnessDataModel(BaseModel)``: the same configuration, for frozen boundary data
  such as tool outputs and events stored as dicts.

Invariants:
- Instances are immutable: assigning a field raises ``pydantic.ValidationError``.
- Unknown keys are rejected (``extra="forbid"``), so a typo in YAML is an error, not a
  silently ignored key.
- Defaults are validated too (``validate_default=True``).
- Subclassing these two bases is the only inheritance allowed for settings; compose
  settings by nesting models as fields.

This module does NOT load or validate data itself: raw configuration goes through the
loaders in ``settings_loading.py`` (``load_settings``, ``load_packaged_settings``,
``parse_settings_text``, ``validate_settings``, ``validate_settings_sequence``).
"""

from pydantic import BaseModel, ConfigDict


class HarnessSettings(BaseModel):
    """Base of every settings model: frozen, rejects unknown keys, validates defaults."""

    model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True)


class HarnessDataModel(BaseModel):
    """Base of frozen boundary data models (tool outputs, events stored as dicts)."""

    model_config = ConfigDict(frozen=True, extra="forbid", validate_default=True)
