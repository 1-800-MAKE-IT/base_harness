"""The one rigid settings pipeline: read, parse strictly, require JSON data, validate strictly.

Contract
--------
Public names (generic over a PEP 695 type parameter bound to ``BaseModel``, so there is
no importable ``SettingsT``):
- ``load_settings(path, settings_type) -> SettingsT`` performs, in order:
  1. read ``path`` as UTF-8 (``configuration_files.read_configuration_file``);
  2. parse it with the strict YAML loader, which also requires a mapping root and
     JSON-compatible data (``yaml_loading.parse_yaml_mapping``; a leading byte order
     mark is skipped and CRLF works);
  3. ``validate_settings``.
  One file is one model: there are no overrides, layers, environment lookups or other
  loaders. A packaged document is
  ``validate_settings(parse_yaml_mapping(read_packaged_configuration(...)), ...)``.
- ``validate_settings(data, settings_type, *, source_description) -> SettingsT``: the
  same rule for data that is already parsed (packaged documents, frontmatter, tool
  configuration, task input).
  The data must be JSON-compatible (``json_compatibility.py``); it is then validated
  with ``settings_type.model_validate_json(json.dumps(data), strict=True)``. Strict JSON
  mode accepts only lossless forms: an array for a tuple, a string for an enum member
  or a ``Path``, an int for a float. It rejects ``"3"`` for an int, ``"true"`` for a
  bool, ``3.0`` for an int, ``true`` for a string and a string for a list. Missing
  values take the defaults declared on the model and nothing else; defaults are not
  re-validated per input (each was checked once, when its class was created:
  ``default_checks.py``).

Errors (only ``ConfigurationError`` subclasses; each names the source):
- ``ConfigurationFileNotFoundError``: there is no file at ``path``
  (``configuration_files.py``).
- ``ConfigurationError``: the path exists but cannot be read (for example a directory).
- ``ConfigurationParseError``: the bytes are not UTF-8, the YAML is invalid or breaks
  a loader rule, the root is not a mapping, or the data is not JSON-compatible.
- ``ConfigurationValidationError``: message ``Configuration in <source> is invalid:``
  then one ``- <field path>: <reason>`` line per failure (``validation_failures.py``).
  Details: ``source`` and ``field_paths`` (comma-separated).

Invariant: no message contains an input value (a value may be a secret pasted into the
wrong field). The ``ValidationError``, whose text includes the inputs, is not chained:
the error is raised ``from None``, so tracebacks cannot print it.

This module does NOT import ``yaml``; parsing lives in ``yaml_loading.py``.
"""

import json
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ValidationError

from base_harness.config.configuration_files import read_configuration_file
from base_harness.config.json_compatibility import require_json_compatible
from base_harness.config.validation_failures import field_problems, validation_failure
from base_harness.config.yaml_loading import parse_yaml_mapping

# ---- The pipeline ----


def load_settings[SettingsT: BaseModel](path: Path, settings_type: type[SettingsT]) -> SettingsT:
    """Load one YAML file into ``settings_type``: read, parse strictly, validate strictly."""
    source = str(path)
    text = read_configuration_file(path)
    data = parse_yaml_mapping(text, source_description=source)

    return validate_settings(data, settings_type, source_description=source)


def validate_settings[SettingsT: BaseModel](
    data: Mapping[str, object],
    settings_type: type[SettingsT],
    *,
    source_description: str,
) -> SettingsT:
    """Validate JSON-compatible data in strict JSON mode; list every failure at once."""
    require_json_compatible(data, source_description=source_description, root_type=settings_type)

    # Only non-dict mappings (such as an ImmutableMapping) reach ``default``: the check
    # above admits no other type that json.dumps cannot write.
    json_text = json.dumps(data, default=dict, allow_nan=False)

    try:
        return settings_type.model_validate_json(json_text, strict=True)
    except ValidationError as error:
        problems = field_problems(error, settings_type)

    # Raised outside the except block and from None: the ValidationError's own text
    # includes the input values, so it must not appear in any traceback.
    raise validation_failure(problems, source_description) from None
