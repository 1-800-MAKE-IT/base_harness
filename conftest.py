"""Repository-wide pytest configuration: the safety net every offline test session runs in.

Contract
--------
A session is either offline (the default) or live, decided once in ``pytest_configure``
from ``BASE_HARNESS_LIVE_TESTS``, before any fixture runs:
- **Offline** (the variable is not ``1``): every test marked ``live`` is skipped, and
  ``fake_credentials_for_the_session`` (autouse, session scope) applies
  ``base_harness.testing.applied_fake_credentials`` for the whole session, with an empty
  temporary directory as ``ANTHROPIC_CONFIG_DIR``. While it is applied:
  - every SDK client can only authenticate with fake credentials (dummy AWS keys and a
    dummy ``ANTHROPIC_API_KEY``); no real credential, token, profile, AWS or boto config
    file or Anthropic profile can be picked up;
  - a client built without an explicit ``base_url`` targets ``http://127.0.0.1:9``
    (``ANTHROPIC_BASE_URL``, ``ANTHROPIC_BEDROCK_MANTLE_BASE_URL``,
    ``ANTHROPIC_BEDROCK_BASE_URL``) and fails to connect, so no test reaches the
    Anthropic API or Amazon Bedrock by accident;
  - subprocesses started by tests inherit the same environment.
  The previous environment is restored exactly when the session ends.
- **Live** (``BASE_HARNESS_LIVE_TESTS=1 uv run python -m pytest -m live``, only with the
  user's approval): every test without the ``live`` marker is deselected and the safety
  net is not applied, so the process holds real credentials and no fake-credential SDK
  client or cached boto3 session. Live and offline tests never share a process: the SDK
  caches its boto3 session per process, so mixing them can never be made safe.

The ``live`` marker (registered in ``pyproject.toml``) marks a test that calls a real
provider, the Anthropic API or Amazon Bedrock.

``restored_logging`` (used by every test that calls ``configure_logging`` or
``open_harness``) restores the root handlers and the changed log levels afterwards.

Invariants
----------
- This file sits at the repository root, the pytest rootdir, so it applies to all three
  test paths (``tests``, ``graphs/tests``, ``evals/tests``) under
  ``--import-mode=importlib``.
- Never weaken it: package conftests may add fixtures, never remove the safety net.
"""

import logging
import os
from collections.abc import Iterator

import pytest

from base_harness.observability import TRACE_LOGGER_NAME, LoggingSettings
from base_harness.testing import applied_fake_credentials

LIVE_TESTS_VARIABLE = "BASE_HARNESS_LIVE_TESTS"
LIVE_SESSION_KEY = pytest.StashKey[bool]()
LIVE_TESTS_SKIP_REASON = (
    f"live test: calls a real provider (the Anthropic API or Amazon Bedrock); run it alone "
    f"with {LIVE_TESTS_VARIABLE}=1 and -m live, with the user's approval"
)


# ---- Session mode --------------------------------------------------------------------------


def pytest_configure(config: pytest.Config) -> None:
    """Decide once, before any fixture runs, whether this is a live session."""
    config.stash[LIVE_SESSION_KEY] = os.environ.get(LIVE_TESTS_VARIABLE) == "1"


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Offline: skip every ``live`` test. Live: deselect every other test."""
    is_live_session = config.stash[LIVE_SESSION_KEY]

    if is_live_session:
        offline_items = [item for item in items if item.get_closest_marker("live") is None]
        config.hook.pytest_deselected(items=offline_items)
        items[:] = [item for item in items if item.get_closest_marker("live") is not None]
        return

    skip_live = pytest.mark.skip(reason=LIVE_TESTS_SKIP_REASON)
    for item in items:
        if item.get_closest_marker("live") is not None:
            item.add_marker(skip_live)


# ---- Safety net ----------------------------------------------------------------------------


@pytest.fixture(autouse=True, scope="session")
def fake_credentials_for_the_session(
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[None]:
    """Run every offline session with fake credentials and tripwire base URLs."""
    if request.config.stash[LIVE_SESSION_KEY]:
        yield
        return

    empty_config_directory = tmp_path_factory.mktemp("anthropic-config")

    with applied_fake_credentials(anthropic_config_directory=empty_config_directory):
        yield


# ---- Logging -------------------------------------------------------------------------------


@pytest.fixture
def restored_logging() -> Iterator[None]:
    """Undo what ``configure_logging`` changes: its handlers and the log levels it sets."""
    root_logger = logging.getLogger()
    watched_names = (TRACE_LOGGER_NAME, *LoggingSettings().quiet_loggers)
    watched_loggers = [root_logger, *(logging.getLogger(name) for name in watched_names)]
    saved_handlers = list(root_logger.handlers)
    saved_levels = [(logger, logger.level) for logger in watched_loggers]

    yield

    for handler in list(root_logger.handlers):
        if handler not in saved_handlers:
            root_logger.removeHandler(handler)
            handler.close()

    for logger, level in saved_levels:
        logger.setLevel(level)
