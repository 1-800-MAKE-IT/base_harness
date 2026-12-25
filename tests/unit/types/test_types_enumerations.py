"""Unit test for ``base_harness.types.enumerations``.

Contract under test
-------------------
- ``EffortLevel`` and ``TraceVerbosity`` have exactly the values the API and the YAML
  settings use.

How a strict settings model reads an enum is covered in ``test_config_settings_loading.py``.
"""

from base_harness.types import EffortLevel, TraceVerbosity


def test_values() -> None:
    assert list(EffortLevel) == ["low", "medium", "high", "xhigh", "max"]
    assert list(TraceVerbosity) == ["silent", "summary", "full"]
