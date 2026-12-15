"""Read configuration text from files and packaged resources (the pipeline's first step).

Contract
--------
Public names:
- ``read_configuration_file(path) -> str``: the file's text, decoded as strict UTF-8.
  ``load_settings`` uses it.
- ``read_packaged_configuration(package, resource_path) -> str``: the same for a
  resource read through ``importlib.resources``, so packaged configs work from wheels
  and zip archives. ``resource_path`` uses ``/`` separators. The ``export-config``
  commands of the workspace CLIs write this text unchanged.
- ``describe_packaged_resource(package, resource_path) -> str``: the source description
  of a packaged document, ``"<package>:<resource_path>"``, so every message about it
  agrees.

Rules:
- The text is returned exactly as decoded: a leading byte order mark stays (PyYAML skips
  it) and line endings are not changed.

Errors (all ``ConfigurationError`` subclasses; details always name the source):
- ``ConfigurationFileNotFoundError``: the file, the package or the resource does not
  exist.
- ``ConfigurationError``: the package name is not an absolute dotted module name (for
  example ``""`` or ``".config"``), or the file exists but cannot be read (for example
  a directory).
- ``ConfigurationParseError``: the bytes are not valid UTF-8.

This module neither parses YAML nor imports ``yaml``; ``yaml_loading.py`` parses.
"""

from importlib import resources
from pathlib import Path

from base_harness.errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    ConfigurationParseError,
)

_UNREADABLE_HINT = "Check that the path names a readable file (not a directory)."
_PACKAGE_NAME_HINT = "Name the package as an absolute dotted module name, such as 'my_app.config'."


# ---- Public readers ----


def read_configuration_file(path: Path) -> str:
    """Return the text of a configuration file, decoded as strict UTF-8."""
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

    return _decode_utf8(data, source)


def read_packaged_configuration(package: str, resource_path: str) -> str:
    """Return the text of a packaged configuration resource, via ``importlib.resources``."""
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

    return _decode_utf8(data, source)


def describe_packaged_resource(package: str, resource_path: str) -> str:
    """Return the source description of a packaged resource: ``<package>:<resource_path>``."""
    return f"{package}:{resource_path}"


# ---- Decoding ----


def _decode_utf8(data: bytes, source: str) -> str:
    """Decode strict UTF-8; a leading byte order mark is left for PyYAML to skip."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ConfigurationParseError(
            f"{source} is not valid UTF-8 text (invalid byte at offset {error.start}).",
            details={"source": source},
        ) from error
