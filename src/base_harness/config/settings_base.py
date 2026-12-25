"""The strict, frozen Pydantic base classes for every settings model and boundary data model.

Contract
--------
Public names:
- ``HarnessSettings(BaseModel)``: the base of every settings model in the library and
  the workspace members. ``model_config = ConfigDict(strict=True, frozen=True,
  extra="forbid", hide_input_in_errors=True)``. It has no fields.
- ``HarnessDataModel(BaseModel)``: the same configuration, for frozen boundary data
  such as tool outputs and events stored as dicts.

Invariants:
- Strict: nothing is coerced. Code that builds a model passes exact types (enum
  members, tuples, ``Path``s, model instances, a ``dict`` or an ``ImmutableMapping``
  for a ``FrozenMapping`` field); data from YAML or JSON goes through
  ``validate_settings``, whose strict JSON mode accepts a string for an enum or a
  ``Path`` and an array for a tuple, and rejects any other type mismatch.
- Instances are immutable: assigning a field raises ``pydantic.ValidationError``.
- A ``ValidationError`` keeps its field path but never prints the rejected value
  (``hide_input_in_errors``): the value may be a secret pasted into the wrong field.
- Unknown keys are rejected (``extra="forbid"``), so a typo in YAML is an error, not a
  silently ignored key.
- A default is written once, on the field that owns it:
  ``Field(default=..., description=...)``, the description stating what the default
  means. A mapping default is ``Field(default_factory=ImmutableMapping, ...)``. Nothing
  else restates or overrides a default. A field with no universally correct value has
  no default (missing means fail); an optional feature may default to ``None`` with
  one documented meaning.
- Subclassing these two bases is the only inheritance allowed for settings; compose
  settings by nesting models as fields.

This module does NOT load or validate data itself: raw configuration goes through
``settings_loading.py``, and it does NOT check defaults.
"""

from pydantic import BaseModel, ConfigDict


class HarnessSettings(BaseModel):
    """Base of every settings model: strict, frozen, and rejects unknown keys."""

    # A rejected value may be a secret, so validation errors never print it.
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", hide_input_in_errors=True)


class HarnessDataModel(BaseModel):
    """Base of frozen boundary data models (tool outputs, events stored as dicts)."""

    # A rejected value may be a secret, so validation errors never print it.
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid", hide_input_in_errors=True)
