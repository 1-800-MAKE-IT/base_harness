"""Unit tests for ``LoggingSettings`` and ``configure_logging``.

Contract under test
-------------------
- ``configure_logging`` is idempotent: calling it twice leaves one console handler and
  one file handler of its own, and handlers it did not install are kept.
- Colour applies only when ``use_colour`` is set: a console trace line with a
  ``trace_outcome`` is wrapped in its ANSI colour (red for ``failure``) with
  ``use_colour=True``, and is bare with ``use_colour=False``.

The tests use the real console and file handlers on the real root logger (the console
output is read through ``capsys``); the root ``conftest.py`` fixture ``restored_logging``
restores the handlers and levels afterwards.
"""

import logging
from pathlib import Path

import pytest

from base_harness.observability import (
    TRACE_LOGGER_NAME,
    TRACE_OUTCOME_ATTRIBUTE,
    LoggingSettings,
    configure_logging,
)

pytestmark = pytest.mark.usefixtures("restored_logging")


def test_reconfiguring_keeps_one_own_handler_of_each_kind_and_foreign_handlers(
    tmp_path: Path,
) -> None:
    root_logger = logging.getLogger()
    foreign_handler = logging.NullHandler()
    root_logger.addHandler(foreign_handler)
    settings = LoggingSettings(log_file_path=tmp_path / "harness.log")

    configure_logging(settings)
    configure_logging(settings)

    handler_names = [handler.get_name() for handler in root_logger.handlers]
    assert handler_names.count("base_harness.console") == 1
    assert handler_names.count("base_harness.file") == 1
    assert foreign_handler in root_logger.handlers


def test_colour_applies_only_when_use_colour_is_set(capsys: pytest.CaptureFixture[str]) -> None:
    trace_logger = logging.getLogger(TRACE_LOGGER_NAME)
    failure = {TRACE_OUTCOME_ATTRIBUTE: "failure"}

    configure_logging(LoggingSettings(use_colour=True))
    trace_logger.info("< Finished agent analyst", extra=failure)
    configure_logging(LoggingSettings(use_colour=False))
    trace_logger.info("< Finished agent analyst", extra=failure)

    assert capsys.readouterr().err.splitlines() == [
        "\x1b[31m< Finished agent analyst\x1b[0m",
        "< Finished agent analyst",
    ]
