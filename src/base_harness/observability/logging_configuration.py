"""Process logging: settings, an idempotent ``configure_logging`` and the JSON log formatter.

Contract
--------
Public names:
- ``LoggingSettings(HarnessSettings)``, strict and frozen: ``level`` and ``trace_level``
  (``"DEBUG"``, ``"INFO"``, ``"WARNING"`` or ``"ERROR"``; both default ``"INFO"``),
  ``json_format: bool`` (default ``False``), ``log_file_path: Path | None`` (default
  ``None``, meaning no file handler) and ``quiet_loggers: tuple[str, ...]`` (default the
  HTTP and SDK loggers below; each is set to WARNING). These fields are the only
  definition of the logging defaults.
- ``configure_logging(settings) -> None``:
  - sets the root logger to ``level``, the trace logger (``base_harness.trace``) to
    ``trace_level`` and every quiet logger to WARNING;
  - installs one console handler (stderr) on the root logger: trace records get a bare
    ``%(message)s`` format, other records the text format (or JSON with
    ``json_format``);
  - installs a file handler for ``log_file_path`` when set (UTF-8, appending, every
    record including trace lines, text or JSON format).
  It is idempotent: it first removes (and closes) only the handlers it installed
  itself, recognised by their names, and never touches other handlers.
- The JSON format is one object per record: ``timestamp`` (ISO 8601, UTC), ``level``,
  ``logger`` and ``message``, plus every ``extra`` attribute of the record and an
  ``exception`` text when one is attached (sorted keys; values JSON cannot represent
  become their ``str()``).

Errors: ``ConfigurationError`` (with the path in ``details``) when the log file or its
directory cannot be opened.

This module does NOT emit trace lines (``trace_sink.py`` does) and is called only by
composition roots, never by library internals.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.errors import ConfigurationError
from base_harness.observability.trace_sink import TRACE_LOGGER_NAME

type LogLevelName = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

_CONSOLE_HANDLER_NAME = "base_harness.console"
_FILE_HANDLER_NAME = "base_harness.file"
_TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# Attributes every LogRecord has; anything else on a record came from ``extra``.
_STANDARD_RECORD_ATTRIBUTES = frozenset(
    vars(logging.LogRecord("", logging.INFO, "", 0, "", None, None))
) | {"message", "asctime"}

# ---- Settings ----


class LoggingSettings(HarnessSettings):
    """How the process logs: levels, format and an optional log file."""

    level: LogLevelName = Field(default="INFO", description="Level of the root logger.")
    trace_level: LogLevelName = Field(
        default="INFO", description="Level of the base_harness.trace logger."
    )
    json_format: bool = Field(
        default=False, description="Whether non-trace console records and file records are JSON."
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

    record_formatter = _record_formatter(json_format=settings.json_format)

    console_handler = logging.StreamHandler()
    console_handler.set_name(_CONSOLE_HANDLER_NAME)
    console_handler.setFormatter(_ConsoleFormatter(record_formatter))
    root_logger.addHandler(console_handler)

    if settings.log_file_path is not None:
        file_handler = _open_file_handler(settings.log_file_path)
        file_handler.set_name(_FILE_HANDLER_NAME)
        file_handler.setFormatter(record_formatter)
        root_logger.addHandler(file_handler)


def _record_formatter(*, json_format: bool) -> logging.Formatter:
    """The formatter for non-trace console records and for file records."""
    if json_format:
        return _JsonFormatter()

    return logging.Formatter(_TEXT_FORMAT)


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


# ---- Formatters ----


class _ConsoleFormatter(logging.Formatter):
    """Bare messages for trace records; the record formatter for everything else."""

    def __init__(self, record_formatter: logging.Formatter) -> None:
        super().__init__("%(message)s")
        self._record_formatter = record_formatter

    def format(self, record: logging.LogRecord) -> str:
        is_trace = record.name == TRACE_LOGGER_NAME or record.name.startswith(
            TRACE_LOGGER_NAME + "."
        )

        if is_trace:
            return super().format(record)

        return self._record_formatter.format(record)


class _JsonFormatter(logging.Formatter):
    """One JSON object per record: timestamp, level, logger, message and extras."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for attribute_name, attribute_value in vars(record).items():
            if attribute_name not in _STANDARD_RECORD_ATTRIBUTES:
                payload[attribute_name] = attribute_value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
