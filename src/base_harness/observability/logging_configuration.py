"""Process logging: settings and an idempotent ``configure_logging``.

Contract
--------
Public names:
- ``LoggingSettings(HarnessSettings)``, strict and frozen: ``level`` and ``trace_level``
  (``"DEBUG"``, ``"INFO"``, ``"WARNING"`` or ``"ERROR"``; both default ``"INFO"``),
  ``json_format: bool`` (default ``False``), ``use_colour: bool`` (default ``False``;
  ANSI colours for trace lines on the console only), ``log_file_path: Path | None``
  (default ``None``, meaning no file handler) and ``quiet_loggers: tuple[str, ...]``
  (default the HTTP and SDK loggers below; each is set to WARNING). These fields are
  the only definition of the logging defaults.
- ``configure_logging(settings) -> None``:
  - sets the root logger to ``level``, the trace logger (``base_harness.trace``) to
    ``trace_level`` and every quiet logger to WARNING;
  - installs one console handler (stderr) on the root logger with the console
    formatter of ``log_formatters.py``: bare (and, with ``use_colour``, coloured) trace
    lines, the text format (or JSON with ``json_format``) for other records;
  - installs a file handler for ``log_file_path`` when set (UTF-8, appending, every
    record including trace lines, text or JSON format, never coloured).
  It is idempotent: it first removes and closes only the handlers it installed
  itself, recognised by their names, and never touches other handlers.

Errors: ``ConfigurationError`` (with the path in ``details``) when the log file or its
directory cannot be opened.

This module does NOT emit trace lines (``trace_sink.py`` does), does NOT define the
formatters (``log_formatters.py`` does) and is called only by composition roots, never
by library internals.
"""

import logging
from pathlib import Path
from typing import Literal

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.errors import ConfigurationError
from base_harness.observability.log_formatters import ConsoleFormatter, build_record_formatter
from base_harness.observability.trace_sink import TRACE_LOGGER_NAME

type LogLevelName = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

_CONSOLE_HANDLER_NAME = "base_harness.console"
_FILE_HANDLER_NAME = "base_harness.file"

# ---- Settings ----


class LoggingSettings(HarnessSettings):
    """How the process logs: levels, format, console colour and an optional log file."""

    level: LogLevelName = Field(default="INFO", description="Level of the root logger.")
    trace_level: LogLevelName = Field(
        default="INFO", description="Level of the base_harness.trace logger."
    )
    json_format: bool = Field(
        default=False, description="Whether non-trace console records and file records are JSON."
    )
    use_colour: bool = Field(
        default=False,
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


def configure_logging(settings: LoggingSettings) -> None:
    """Install (or reinstall) the library's handlers and levels; see the module contract.

    Raises:
        ConfigurationError: The log file cannot be opened.
    """
    root_logger = logging.getLogger()

    for handler in list(root_logger.handlers):
        if handler.get_name() in (_CONSOLE_HANDLER_NAME, _FILE_HANDLER_NAME):
            root_logger.removeHandler(handler)
            handler.close()

    root_logger.setLevel(settings.level)
    logging.getLogger(TRACE_LOGGER_NAME).setLevel(settings.trace_level)

    for logger_name in settings.quiet_loggers:
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    record_formatter = build_record_formatter(json_format=settings.json_format)

    console_handler = logging.StreamHandler()
    console_handler.set_name(_CONSOLE_HANDLER_NAME)
    console_handler.setFormatter(ConsoleFormatter(record_formatter, use_colour=settings.use_colour))
    root_logger.addHandler(console_handler)

    if settings.log_file_path is not None:
        file_handler = _open_file_handler(settings.log_file_path)
        file_handler.set_name(_FILE_HANDLER_NAME)
        file_handler.setFormatter(record_formatter)
        root_logger.addHandler(file_handler)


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
