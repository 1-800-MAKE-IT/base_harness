"""The configuration error: a configuration problem that the library itself detects.

Contract
--------
Public name (a ``HarnessError`` subclass; it sets only ``error_code`` and
``default_hint``):
- ``ConfigurationError``: the base and only class of this area (code
  ``configuration.invalid``). Library code raises it for a configuration problem it
  detects outside settings validation, for example an identifier that breaks its rule
  (``base_harness.types.identifiers``) or a ``RunnableConfig`` without a run context.

Loading a settings file never raises it: config is load-and-crash (L3), so
``base_harness.config`` lets ``FileNotFoundError``, ``yaml.YAMLError``, ``TypeError``
and ``pydantic.ValidationError`` propagate raw.

It is a setup or programming error: it is not ``recoverable_by_model``, so it
propagates instead of becoming an error tool result.

This module does NOT build the messages; the raisers do.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class ConfigurationError(HarnessError):
    """The configuration is invalid."""

    error_code = ErrorCode.CONFIGURATION_INVALID
    default_hint = "Fix the configuration named in the message."
