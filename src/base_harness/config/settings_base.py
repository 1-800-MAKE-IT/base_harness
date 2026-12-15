"""The strict, frozen Pydantic base classes for every settings model and boundary data model.

Contract
--------
Public names:
- ``HarnessSettings(BaseModel)``: the base of every settings model in the library and
  the workspace members. ``model_config = ConfigDict(strict=True, frozen=True,
  extra="forbid")``. It has no fields.
- ``HarnessDataModel(BaseModel)``: the same configuration, for frozen boundary data
  such as tool outputs and events stored as dicts.

Invariants:
- Strict: nothing is coerced. Code that builds a model passes exact types (enum
  members, tuples, ``Path``s, ``dict``s for ``FrozenMapping`` fields); data from YAML
  or JSON goes through ``validate_settings``, whose strict JSON mode accepts only the
  lossless JSON forms of those types.
- Instances are immutable: assigning a field raises ``pydantic.ValidationError``.
- Unknown keys are rejected (``extra="forbid"``), so a typo in YAML is an error, not a
  silently ignored key.
- Defaults are declared once, explicitly, on the field that owns them:
  ``Field(default=..., description=...)``, the description stating what the default
  means. Nothing else restates or overrides a default. A field with no universally
  correct value has no default (missing means fail); an optional feature may default to
  ``None`` with one documented meaning. Defaults are written in their exact types and
  are not re-validated.
- Subclassing these two bases is the only inheritance allowed for settings; compose
  settings by nesting models as fields.

This module does NOT load or validate data itself: raw configuration goes through
``load_settings`` or ``validate_settings`` (``settings_loading.py``).
"""

from pydantic import BaseModel, ConfigDict


class HarnessSettings(BaseModel):
    """Base of every settings model: strict, frozen, rejects unknown keys."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class HarnessDataModel(BaseModel):
    """Base of frozen boundary data models (tool outputs, events stored as dicts)."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")
