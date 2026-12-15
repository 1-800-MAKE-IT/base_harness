"""Errors raised while loading, interpolating or validating configuration.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code`` and
``default_hint``):
- ``ConfigurationError``: the base of this area (code ``configuration.invalid``). Also
  raised directly for configuration problems with no narrower class, for example a
  configuration file that exists but cannot be read.
- ``ConfigurationFileNotFoundError``: a configuration file or packaged resource is missing.
- ``ConfigurationParseError``: configuration text cannot be parsed: invalid YAML, a
  document root of the wrong kind, text that is not UTF-8, or a malformed
  ``${env:...}`` placeholder.
- ``ConfigurationValidationError``: Pydantic validation failed. Its message lists each
  failing field path and its reason, one per line (``base_harness.config`` builds it).
- ``EnvironmentVariableMissingError``: a ``${env:NAME}`` placeholder names an unset
  variable and gives no default.

These are setup or programming errors: none is ``recoverable_by_model``, so they
propagate instead of becoming error tool results.

This module does NOT build the messages; the raisers in ``base_harness.config`` and
``base_harness.types`` do.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class ConfigurationError(HarnessError):
    """The configuration is invalid."""

    error_code = ErrorCode.CONFIGURATION_INVALID
    default_hint = "Check the configuration value named in the message against its settings model."


# ---- Reading and parsing ----


class ConfigurationFileNotFoundError(ConfigurationError):
    """A configuration file or packaged configuration resource does not exist."""

    error_code = ErrorCode.CONFIGURATION_FILE_NOT_FOUND
    default_hint = (
        "Check the path (relative paths resolve from the current working directory), "
        "or the package and resource names for packaged configuration."
    )


class ConfigurationParseError(ConfigurationError):
    """Configuration text cannot be parsed (YAML syntax, document root, encoding, placeholders)."""

    error_code = ErrorCode.CONFIGURATION_PARSE_FAILED
    default_hint = (
        "Fix the text at the reported line and column. YAML indentation uses spaces, the "
        "file must be UTF-8, and placeholders look like ${env:NAME} or ${env:NAME:-default}."
    )


# ---- Validation and environment ----


class ConfigurationValidationError(ConfigurationError):
    """Configuration data failed validation against its settings model.

    The message lists each failing field path and its reason, one per line.
    """

    error_code = ErrorCode.CONFIGURATION_VALIDATION_FAILED
    default_hint = "Fix each listed field. Paths use dots for keys and [index] for list items."


class EnvironmentVariableMissingError(ConfigurationError):
    """A ``${env:NAME}`` placeholder names an unset environment variable and has no default."""

    error_code = ErrorCode.CONFIGURATION_ENVIRONMENT_VARIABLE_MISSING
    default_hint = (
        "Set the environment variable before starting, or give a default with ${env:NAME:-default}."
    )
