"""Unit tests for ``LoggingSettings`` and ``configure_logging``.

Contract under test
-------------------
- ``configure_logging`` is idempotent: calling it twice leaves one console handler of
  its own, and handlers it did not install are kept.
- It sets the root level, the trace logger's level and WARNING on every quiet logger.
- The console handler gives trace records a bare ``%(message)s`` format and other
  records the text format, or JSON with ``json_format``.
- The JSON format has ``timestamp``, ``level``, ``logger`` and ``message`` plus every
  ``extra`` attribute and an ``exception`` text.
- ``log_file_path`` adds a file handler that receives every record, trace lines
  included; reconfiguring without it removes and closes that handler. An unopenable
  path raises ``ConfigurationError``.
- ``LoggingSettings`` rejects an unknown level name.
"""

import json
import logging
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationError, ConfigurationValidationError
from base_harness.observability import TRACE_LOGGER_NAME, LoggingSettings, configure_logging

WATCHED_LOGGER_NAMES = (TRACE_LOGGER_NAME, *LoggingSettings().quiet_loggers)


@pytest.fixture(autouse=True)
def restored_logging() -> Iterator[None]:
    root_logger = logging.getLogger()
    watched_loggers = [root_logger, *(logging.getLogger(name) for name in WATCHED_LOGGER_NAMES)]
    saved_handlers = list(root_logger.handlers)
    saved_levels = [(logger, logger.level) for logger in watched_loggers]

    yield

    for handler in list(root_logger.handlers):
        if handler not in saved_handlers:
            root_logger.removeHandler(handler)
            handler.close()
    for logger, level in saved_levels:
        logger.setLevel(level)


def installed_handler(name: str) -> logging.Handler:
    [handler] = [h for h in logging.getLogger().handlers if h.get_name() == name]
    return handler


def record(logger_name: str, message: str, **extra: object) -> logging.LogRecord:
    log_record = logging.makeLogRecord(
        {"name": logger_name, "levelno": logging.ERROR, "levelname": "ERROR", "msg": message}
    )
    for attribute_name, value in extra.items():
        setattr(log_record, attribute_name, value)
    return log_record


def test_reconfiguring_keeps_one_own_handler_and_foreign_handlers() -> None:
    foreign_handler = logging.NullHandler()
    logging.getLogger().addHandler(foreign_handler)

    configure_logging(LoggingSettings())
    configure_logging(LoggingSettings())

    assert installed_handler("base_harness.console") is not None
    assert foreign_handler in logging.getLogger().handlers


def test_levels_and_quiet_loggers_are_set() -> None:
    configure_logging(LoggingSettings(level="WARNING", trace_level="DEBUG"))

    assert logging.getLogger().level == logging.WARNING
    assert logging.getLogger(TRACE_LOGGER_NAME).level == logging.DEBUG
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("botocore").level == logging.WARNING


@pytest.mark.parametrize("json_format", [False, True])
def test_console_shows_trace_lines_bare(json_format: bool) -> None:
    configure_logging(LoggingSettings(json_format=json_format))
    formatter = installed_handler("base_harness.console").formatter
    assert formatter is not None

    trace_text = formatter.format(record(TRACE_LOGGER_NAME, "> Entering agent analyst"))
    other_text = formatter.format(record("base_harness.agents", "boom"))

    assert trace_text == "> Entering agent analyst"
    if json_format:
        assert json.loads(other_text)["message"] == "boom"
    else:
        assert other_text.endswith(" ERROR base_harness.agents: boom")


def test_json_format_has_core_fields_extras_and_exception() -> None:
    configure_logging(LoggingSettings(json_format=True))
    formatter = installed_handler("base_harness.console").formatter
    assert formatter is not None

    try:
        raise ValueError("bad value")
    except ValueError:
        failing = record("base_harness.models", "call failed", run_identifier="r1")
        failing.exc_info = sys.exc_info()

    payload = json.loads(formatter.format(failing))

    assert {"timestamp", "level", "logger", "message", "run_identifier", "exception"} <= set(
        payload
    )
    assert payload["level"] == "ERROR"
    assert payload["logger"] == "base_harness.models"
    assert payload["run_identifier"] == "r1"
    assert "ValueError: bad value" in payload["exception"]


def test_log_file_receives_every_record_until_removed(tmp_path: Path) -> None:
    log_file_path = tmp_path / "logs" / "harness.log"
    configure_logging(LoggingSettings(log_file_path=log_file_path))

    logging.getLogger("base_harness.tests").warning("plain record")
    logging.getLogger(TRACE_LOGGER_NAME).info("trace line")
    configure_logging(LoggingSettings())

    contents = log_file_path.read_text(encoding="utf-8")
    assert "WARNING base_harness.tests: plain record" in contents
    assert f"INFO {TRACE_LOGGER_NAME}: trace line" in contents
    assert [h.get_name() for h in logging.getLogger().handlers].count("base_harness.file") == 0


def test_unopenable_log_file_raises_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError) as raised:
        configure_logging(LoggingSettings(log_file_path=tmp_path))

    assert raised.value.details["log_file_path"] == str(tmp_path)


def test_unknown_level_name_is_rejected() -> None:
    with pytest.raises(ConfigurationValidationError, match="level"):
        validate_settings({"level": "TRACE"}, LoggingSettings, source_description="test")
