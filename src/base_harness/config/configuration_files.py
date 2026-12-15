"""Load YAML mappings from configuration files and packaged resources.

Contract
--------
Public names:
- ``load_yaml_mapping(path) -> dict[str, object]``: reads a UTF-8 file and parses it with
  ``yaml_loading.parse_yaml_mapping_text`` (the strict loader; an empty file gives
  ``{}``).
- ``load_packaged_yaml_mapping(package, resource_path) -> dict[str, object]``: the same
  for a resource read through ``importlib.resources``, so packaged configs work from
  wheels and zip archives. ``resource_path`` uses ``/`` separators.
- ``describe_packaged_resource(package, resource_path) -> str``: the source description
  of a packaged resource (``"<package>:<resource_path>"``), shared with
  ``settings_loading.py`` so every message about it agrees.

Rules:
- Files are decoded as UTF-8. A leading byte order mark stays in the text and PyYAML
  skips it (the YAML spec allows one at the start of a stream); CRLF line endings work.

Errors (all ``ConfigurationError`` subclasses; details always name the source):
- ``ConfigurationFileNotFoundError``: the file, the package or the resource does not
  exist.
- ``ConfigurationError``: the package name is not an absolute dotted module name (for
  example ``""`` or ``".config"``), or the file exists but cannot be read (for example
  a directory).
- ``ConfigurationParseError``: the bytes are not valid UTF-8, or the YAML is invalid
  (see ``yaml_loading.py``).

This module does NOT import ``yaml``; parsing lives in ``yaml_loading.py``.
"""

from importlib import resources
from pathlib import Path

from base_harness.config.yaml_loading import parse_yaml_mapping_text
from base_harness.errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    ConfigurationParseError,
)

_UNREADABLE_HINT = "Check that the path names a readable file (not a directory)."
_PACKAGE_NAME_HINT = "Name the package as an absolute dotted module name, such as 'my_app.config'."


# ---- Public loaders ----


def load_yaml_mapping(path: Path) -> dict[str, object]:
    """Load a YAML file whose root is a mapping (an empty file gives ``{}``)."""
    source = str(path)

    try:
        data = path.read_bytes()
    except FileNotFoundError as error:
        raise ConfigurationFileNotFoundError(
            f"Configuration file not found: {source}", details={"source": source}
        ) from error
    except OSError as error:
        raise ConfigurationError(
            f"Cannot read configuration file {source}: {error}",
            hint=_UNREADABLE_HINT,
            details={"source": source},
        ) from error

    return parse_yaml_mapping_text(_decode_utf8(data, source), source_description=source)


def load_packaged_yaml_mapping(package: str, resource_path: str) -> dict[str, object]:
    """Load a packaged YAML resource whose root is a mapping, via ``importlib.resources``."""
    source = describe_packaged_resource(package, resource_path)
    details = {"source": source, "package": package, "resource_path": resource_path}

    try:
        package_root = resources.files(package)
    except ModuleNotFoundError as error:
        raise ConfigurationFileNotFoundError(
            f"Packaged configuration not found: {source} (no package {package!r}).",
            details=details,
        ) from error
    except (ValueError, TypeError) as error:
        # importlib raises ValueError for "" and TypeError for relative names like ".x".
        raise ConfigurationError(
            f"Invalid package name {package!r} for packaged configuration {source}: "
            "the package must be an absolute dotted module name.",
            hint=_PACKAGE_NAME_HINT,
            details=details,
        ) from error

    try:
        data = package_root.joinpath(*resource_path.split("/")).read_bytes()
    except FileNotFoundError as error:
        raise ConfigurationFileNotFoundError(
            f"Packaged configuration not found: {source}", details=details
        ) from error
    except OSError as error:
        raise ConfigurationError(
            f"Cannot read packaged configuration {source}: {error}",
            hint=_UNREADABLE_HINT,
            details=details,
        ) from error

    return parse_yaml_mapping_text(_decode_utf8(data, source), source_description=source)


def describe_packaged_resource(package: str, resource_path: str) -> str:
    """Return the source description of a packaged resource: ``<package>:<resource_path>``."""
    return f"{package}:{resource_path}"


# ---- Decoding ----


def _decode_utf8(data: bytes, source: str) -> str:
    """Decode UTF-8 bytes; a leading byte order mark is left for PyYAML to skip."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ConfigurationParseError(
            f"{source} is not valid UTF-8 text (invalid byte at offset {error.start}).",
            details={"source": source},
        ) from error
