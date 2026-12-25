"""Unit tests for ``LoggingSettings`` and ``configured_logging``.

Contract under test
-------------------
- Inside the block a trace line is bare and wrapped in the ANSI colour of its outcome (bare
  only, without ``use_colour``) on the console, while any other record has the text format;
  the log file has every record in the text format, without colour; quiet loggers are at
  WARNING.
- After the block, also when it raises, the handlers are closed and gone, the levels are as
  before, and a handler installed by somebody else is still there.
- A log file that cannot be opened raises ``ConfigurationError`` and changes nothing.

The tests use the real handlers on the real root logger; the console is read with ``capsys``.
"""

import contextlib
import logging
from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError
from base_harness.observability import (
    TRACE_LOGGER_NAME,
    TRACE_OUTCOME_ATTRIBUTE,
    LoggingSettings,
    configured_logging,
)

QUIET_LOGGER = logging.getLogger("httpx")


def logging_state() -> tuple[list[logging.Handler], int, int]:
    root_logger = logging.getLogger()
    return list(root_logger.handlers), root_logger.level, QUIET_LOGGER.level


def test_console_and_file_formats_apply_until_the_block_ends(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log_path = tmp_path / "logs" / "harness.log"
    trace_logger = logging.getLogger(TRACE_LOGGER_NAME)
    state_before = logging_state()

    settings = LoggingSettings(log_file_path=log_path)

    with contextlib.suppress(RuntimeError), configured_logging(settings):
        for outcome in ("success", "failure", "warning"):
            trace_logger.info(outcome, extra={TRACE_OUTCOME_ATTRIBUTE: outcome})
        logging.getLogger("application").info("Not a trace line.")
        assert QUIET_LOGGER.level == logging.WARNING
        file_handler = logging.getLogger().handlers[-1]
        assert isinstance(file_handler, logging.FileHandler)
        raise RuntimeError("The run broke")

    assert logging_state() == state_before
    console_lines = capsys.readouterr().err.splitlines()
    assert console_lines[:3] == [
        "\x1b[32msuccess\x1b[0m",
        "\x1b[31mfailure\x1b[0m",
        "\x1b[33mwarning\x1b[0m",
    ]
    assert console_lines[3].endswith(" INFO application: Not a trace line.")

    file_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert file_lines[0].endswith(f" INFO {TRACE_LOGGER_NAME}: success")
    assert file_lines[3] == console_lines[3]
    assert file_handler.stream is None  # Closed: the file can be moved or deleted.


def test_no_colour_without_use_colour(capsys: pytest.CaptureFixture[str]) -> None:
    with configured_logging(LoggingSettings(use_colour=False)):
        failure = {TRACE_OUTCOME_ATTRIBUTE: "failure"}
        logging.getLogger(TRACE_LOGGER_NAME).info("< Finished", extra=failure)

    assert capsys.readouterr().err == "< Finished\n"


def test_an_unusable_log_file_changes_nothing(tmp_path: Path) -> None:
    state_before = logging_state()

    with (
        pytest.raises(ConfigurationError, match="log file"),
        configured_logging(LoggingSettings(level="ERROR", log_file_path=tmp_path)),
    ):
        pass

    assert logging_state() == state_before
