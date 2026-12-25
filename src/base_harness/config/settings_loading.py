"""Load and crash: YAML text to a strict, frozen settings model, with raw errors (L3).

Contract
--------
Public names (each generic over a PEP 695 type parameter ``SettingsT`` bound to
``BaseModel``, so there is no importable ``SettingsT``):
- ``validate_settings(data, settings_type) -> SettingsT``: validates already-parsed
  data with ``settings_type.model_validate_json(json.dumps(data), strict=True)``.
- ``validate_yaml_text(text, settings_type) -> SettingsT``: ``yaml.safe_load`` on
  ``text``, then ``validate_settings``.
- ``load_settings(path, settings_type) -> SettingsT``: reads ``path`` as UTF-8, then
  ``validate_yaml_text``.
- ``load_packaged_settings(package, resource_name, settings_type) -> SettingsT``: reads
  the resource ``resource_name`` of ``package`` as UTF-8 through
  ``importlib.resources`` (wheel-safe), then ``validate_yaml_text``.

Validation:
- Strict JSON mode accepts a string for an enum member or a ``Path`` and an array for
  a tuple, and rejects any other type mismatch: ``"3"`` for an int, ``"true"`` for a
  bool and a string for a list all fail.
- ``yaml.safe_load`` follows YAML 1.1 and is used as is: ``yes``/``on``/``off`` load as
  booleans, ``010`` as octal, ``1:30`` as sexagesimal, a repeated key keeps its last
  value, ``.nan`` and ``.inf`` load as floats, and ``json.dumps`` turns non-string keys
  into strings. Quote a value to keep it a string.
- Missing keys take the defaults declared on the model and nothing else. One file is
  one model: there are no overrides, layers, environment lookups or other loaders.

Errors: every error propagates raw (nothing here catches, wraps or rewords an
exception), for example:
- read errors (``FileNotFoundError``, ``PermissionError``, ``UnicodeDecodeError``);
- package import errors (``ModuleNotFoundError``);
- ``yaml.YAMLError``: the text is not valid YAML; its message quotes the line, so never
  put a secret in a YAML file;
- ``TypeError`` from ``json.dumps``, for example for a YAML date;
- ``pydantic.ValidationError``: the data does not match ``settings_type``.

This is the only module in the codebase that imports ``yaml``. It does NOT define any
settings models.
"""

import importlib.resources
import json
from pathlib import Path

import yaml
from pydantic import BaseModel

# ---- Validation of parsed data ----


def validate_settings[SettingsT: BaseModel](
    data: object,
    settings_type: type[SettingsT],
) -> SettingsT:
    """Validate parsed data against ``settings_type`` in strict JSON mode."""
    return settings_type.model_validate_json(json.dumps(data), strict=True)


# ---- YAML text ----


def validate_yaml_text[SettingsT: BaseModel](
    text: str,
    settings_type: type[SettingsT],
) -> SettingsT:
    """Parse ``text`` with ``yaml.safe_load``, then validate it against ``settings_type``."""
    return validate_settings(yaml.safe_load(text), settings_type)


# ---- Files and packaged resources ----


def load_settings[SettingsT: BaseModel](
    path: Path,
    settings_type: type[SettingsT],
) -> SettingsT:
    """Load the YAML file at ``path`` into ``settings_type``."""
    return validate_yaml_text(path.read_text(encoding="utf-8"), settings_type)


def load_packaged_settings[SettingsT: BaseModel](
    package: str,
    resource_name: str,
    settings_type: type[SettingsT],
) -> SettingsT:
    """Load the packaged YAML resource ``resource_name`` of ``package`` into ``settings_type``."""
    resource = importlib.resources.files(package).joinpath(resource_name)
    text = resource.read_text(encoding="utf-8")

    return validate_yaml_text(text, settings_type)
