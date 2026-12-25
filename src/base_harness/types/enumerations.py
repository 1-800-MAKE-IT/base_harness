"""Shared enumerations used by settings across packages: effort level and trace verbosity.

Contract
--------
Public names:
- ``EffortLevel(StrEnum)``: the model effort sent as ``output_config.effort``. Members
  ``LOW``, ``MEDIUM``, ``HIGH``, ``XHIGH`` and ``MAX``, with the API's values ``low``,
  ``medium``, ``high``, ``xhigh`` and ``max``.
- ``TraceVerbosity(StrEnum)``: how much the trace logs show. Members ``SILENT``,
  ``SUMMARY`` and ``FULL`` (values ``silent``, ``summary`` and ``full``). There is no
  ``off``: PyYAML reads a bare ``off`` as the boolean false, which strict validation
  rejects.

Invariants:
- This module is the ONLY definition of each enumeration; other packages import or
  re-export these classes and never redefine the values.
- Member names are the values upper-cased, so they read the same in Python and YAML.
- Being ``StrEnum``s, members compare equal to their string values and serialise as
  plain strings. Strict JSON-mode validation accepts the string value from YAML
  (``effort: xhigh``); code passes the member itself.

This module does NOT decide which effort a role uses (that lives in YAML settings) and
does NOT render traces (``observability`` does).
"""

from enum import StrEnum


class EffortLevel(StrEnum):
    """The model effort level (``output_config.effort`` in the Messages API)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"


class TraceVerbosity(StrEnum):
    """How much detail the readable trace logs show."""

    SILENT = "silent"
    SUMMARY = "summary"
    FULL = "full"
