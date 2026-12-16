"""The log formatters that ``configure_logging`` installs: console (with colour) and JSON.

Contract
--------
Public names (internal to ``observability``; ``logging_configuration.py`` is the user):
- ``build_record_formatter(*, json_format: bool) -> logging.Formatter``: the formatter for
  non-trace console records and for every file record: the text format
  ``%(asctime)s %(levelname)s %(name)s: %(message)s``, or ``JsonFormatter``.
- ``ConsoleFormatter(record_formatter, *, use_colour: bool)``: trace records (logger
  ``base_harness.trace`` or a child) as their bare message; every other record through
  ``record_formatter``. With ``use_colour``, a trace record carrying a ``trace_outcome``
  is wrapped in ANSI colour: green for ``success``, red for ``failure``, yellow for
  ``warning``.
- ``JsonFormatter``: one JSON object per record: ``timestamp`` (ISO 8601, UTC),
  ``level``, ``logger`` and ``message``, plus every ``extra`` attribute of the record
  (``trace_outcome`` included) and an ``exception`` text when one is attached (sorted
  keys; values JSON cannot represent become their ``str()``).

Invariants: ANSI codes appear only in console output, never in file or JSON records;
formatters hold only immutable configuration.

This module does NOT install handlers or set levels (``logging_configuration.py``).
"""

import json
import logging
from datetime import UTC, datetime

from base_harness.observability.trace_sink import TRACE_LOGGER_NAME, TRACE_OUTCOME_ATTRIBUTE

_TEXT_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_RESET = "\x1b[0m"

# Attributes every LogRecord has; anything else on a record came from ``extra``.
_STANDARD_RECORD_ATTRIBUTES = frozenset(
    vars(logging.LogRecord("", logging.INFO, "", 0, "", None, None))
) | {"message", "asctime"}


def build_record_formatter(*, json_format: bool) -> logging.Formatter:
    """The formatter for non-trace console records and for file records."""
    if json_format:
        return JsonFormatter()

    return logging.Formatter(_TEXT_FORMAT)


# ---- Console ----


class ConsoleFormatter(logging.Formatter):
    """Bare (optionally coloured) trace records; the record formatter for the rest."""

    def __init__(self, record_formatter: logging.Formatter, *, use_colour: bool) -> None:
        super().__init__("%(message)s")
        self._record_formatter = record_formatter
        self._use_colour = use_colour

    def format(self, record: logging.LogRecord) -> str:
        """Format one record for the console (see the module contract)."""
        is_trace = record.name == TRACE_LOGGER_NAME or record.name.startswith(
            TRACE_LOGGER_NAME + "."
        )

        if not is_trace:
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


# ---- JSON ----


class JsonFormatter(logging.Formatter):
    """One JSON object per record: timestamp, level, logger, message and extras."""

    def format(self, record: logging.LogRecord) -> str:
        """Format one record as a single-line JSON object."""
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
