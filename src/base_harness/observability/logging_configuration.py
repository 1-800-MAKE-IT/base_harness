"""Process logging: settings, the ``configured_logging`` block and the console formatter.

Contract
--------
Public names:
- ``LogLevelName``: ``"DEBUG"``, ``"INFO"``, ``"WARNING"`` or ``"ERROR"``.
- ``LoggingSettings(HarnessSettings)``, strict and frozen: ``level`` (default
  ``"INFO"``), ``use_colour: bool`` (default ``True``; ANSI colours for trace lines on
  the console only), ``log_file_path: Path | None`` (default ``None``, meaning no file
  handler) and ``quiet_loggers: tuple[str, ...]`` (default the HTTP and SDK loggers
  below; each is set to WARNING). These fields are the only definition of the logging
  defaults.
- ``configured_logging(settings)``: a context manager. While its block runs:
  - the root logger has ``level`` and every quiet logger has WARNING;
  - the root logger has one more console handler (stderr) with ``ConsoleFormatter``: bare
    (and, with ``use_colour``, coloured) trace lines, the text format
    ``%(asctime)s %(levelname)s %(name)s: %(message)s`` for other records;
  - and, when ``log_file_path`` is set, a file handler (UTF-8, appending, every record in
    the text format, trace lines included, never coloured).
  At the end its handlers are closed and removed and every level is as before; other
  handlers are never touched. Logging is process-wide, so two overlapping blocks each
  print every line.
- ``ConsoleFormatter(record_formatter, *, use_colour: bool)``: trace records (logger
  ``base_harness.trace``) as their bare message; every other record through
  ``record_formatter``. With ``use_colour``, a trace record carrying a ``trace_outcome``
  is wrapped in ANSI colour: green for ``success``, red for ``failure``, yellow for
  ``warning``.

Errors: ``ConfigurationError`` (with the path in ``details``) when the log file or its
directory cannot be opened; nothing has changed then.

This module does NOT emit trace lines (``trace_sink.py`` does) and is used only by
composition roots, never by library internals.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.errors import ConfigurationError
from base_harness.observability.trace_sink import TRACE_LOGGER_NAME, TRACE_OUTCOME_ATTRIBUTE

type LogLevelName = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

_TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_RESET = "\x1b[0m"

# ---- Settings ----


class LoggingSettings(HarnessSettings):
    """How the process logs: level, console colour, an optional log file and quiet loggers."""

    level: LogLevelName = Field(default="INFO", description="Level of the root logger.")
    use_colour: bool = Field(
        default=True,
        description="Whether console trace lines carry ANSI colours (green, red, yellow).",
    )
    log_file_path: Path | None = Field(
        default=None, description="File that receives every record; None means no file handler."
    )
    quiet_loggers: tuple[str, ...] = Field(
        default=("httpx", "httpx2", "httpcore", "httpcore2", "anthropic", "botocore", "urllib3"),
        description="Loggers set to WARNING, to keep HTTP and SDK chatter out of the logs.",
    )


# ---- Configuration ----


@contextmanager
def configured_logging(settings: LoggingSettings) -> Iterator[None]:
    """Log as ``settings`` say until the block ends; see the module contract.

    Raises:
        ConfigurationError: The log file cannot be opened.
    """
    # ---- 1. The handlers ----
    record_formatter = logging.Formatter(_TEXT_FORMAT)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(ConsoleFormatter(record_formatter, use_colour=settings.use_colour))
    handlers: list[logging.Handler] = [console_handler]

    if settings.log_file_path is not None:
        file_handler = _open_file_handler(settings.log_file_path)
        file_handler.setFormatter(record_formatter)
        handlers.append(file_handler)

    # ---- 2. Install them, and set the levels ----
    root_logger = logging.getLogger()
    quiet_loggers = [logging.getLogger(name) for name in settings.quiet_loggers]
    levels_before = [(logger, logger.level) for logger in (root_logger, *quiet_loggers)]

    root_logger.setLevel(settings.level)

    for quiet_logger in quiet_loggers:
        quiet_logger.setLevel(logging.WARNING)

    for handler in handlers:
        root_logger.addHandler(handler)

    try:
        yield

    # ---- 3. Undo both ----
    finally:
        for handler in handlers:
            root_logger.removeHandler(handler)
            handler.close()

        for logger, level in levels_before:
            logger.setLevel(level)


def _open_file_handler(path: Path) -> logging.FileHandler:
    """Open the log file for appending, creating its directory."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return logging.FileHandler(path, encoding="utf-8")
    except OSError as error:
        raise ConfigurationError(
            "The log file cannot be opened for appending.",
            hint="Point `log_file_path` at a writable file in a writable directory.",
            details={"log_file_path": str(path)},
        ) from error


# ---- Console formatter ----


class ConsoleFormatter(logging.Formatter):
    """Bare (optionally coloured) trace records; the record formatter for the rest."""

    def __init__(self, record_formatter: logging.Formatter, *, use_colour: bool) -> None:
        super().__init__("%(message)s")
        self._record_formatter = record_formatter
        self._use_colour = use_colour

    def format(self, record: logging.LogRecord) -> str:
        """Format one record for the console (see the module contract)."""
        if record.name != TRACE_LOGGER_NAME:
            return self._record_formatter.format(record)

        message = super().format(record)
        colour = _ansi_colour(getattr(record, TRACE_OUTCOME_ATTRIBUTE, None))

        if not self._use_colour or colour is None:
            return message

        return f"{colour}{message}{_RESET}"


def _ansi_colour(trace_outcome: object) -> str | None:
    """The ANSI colour of a trace outcome, or ``None`` for a neutral line."""
    match trace_outcome:
        case "success":
            return "\x1b[32m"
        case "failure":
            return "\x1b[31m"
        case "warning":
            return "\x1b[33m"
        case _:
            return None
