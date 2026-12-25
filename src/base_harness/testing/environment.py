"""Fake credentials and tripwire base URLs, so tests can only ever reach the fake server.

Contract
--------
``applied_fake_credentials()`` is a context manager that, for its duration, makes ``os.environ``
safe for the real SDK clients:
- dummy credentials, so every client can authenticate against ``FakeClaudeServer``:
  ``AWS_ACCESS_KEY_ID``, ``AWS_SECRET_ACCESS_KEY`` (botocore signs SigV4 with them),
  ``AWS_REGION=us-east-1`` and ``ANTHROPIC_API_KEY`` (sent as ``Authorization: Bearer``);
- tripwire base URLs: ``ANTHROPIC_BASE_URL``, ``ANTHROPIC_BEDROCK_MANTLE_BASE_URL`` and
  ``ANTHROPIC_BEDROCK_BASE_URL`` are ``http://127.0.0.1:9`` (the discard port, where
  nothing listens), so a client built without ``base_url`` fails to connect instead of
  reaching a real service;
- no proxy: ``NO_PROXY=127.0.0.1`` keeps every request to the fake server on this machine
  (it also stops Python reading a proxy from the Windows registry);
- no LangSmith tracing, which would upload every prompt and tool result: its four switches
  are removed;
- no other credential source, even when a test deletes the dummy keys: it removes
  every variable the SDK or botocore would read a real credential, token, profile or
  extra header from (``REMOVED_VARIABLES``: ``ANTHROPIC_AUTH_TOKEN``,
  ``ANTHROPIC_PROFILE``, ``ANTHROPIC_CUSTOM_HEADERS``, the federation variables,
  ``ANTHROPIC_AWS_API_KEY``, the AWS session token and its expiration, the account id,
  both profile variables, the web
  identity, role and container variables and the legacy ``AWS_CREDENTIAL_FILE``, which
  botocore would fail to open rather than skip), and every per-service bearer token
  ``AWS_BEARER_TOKEN_*`` (``AWS_BEARER_TOKEN_BEDROCK`` included); it points
  ``AWS_CONFIG_FILE``, ``AWS_SHARED_CREDENTIALS_FILE``, ``BOTO_CONFIG`` and
  ``ANTHROPIC_CONFIG_DIR`` at paths that do not exist, and sets
  ``AWS_EC2_METADATA_DISABLED=true`` so botocore never asks the instance metadata endpoint;
- on exit, also when the body raises, every touched variable gets back its previous
  value, or is removed again if it was absent: the environment is restored exactly.

Invariants
----------
- Keeps the previous (possibly real) values only to restore them; never logs or
  returns them.
- Every variable name was checked against the ``anthropic`` 2.20.0, ``botocore`` and
  ``langsmith`` sources.
- ``os.environ`` is process-global: do not use this concurrently from several threads
  that each expect their own environment.

This module does not construct SDK clients.
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

FAKE_ACCESS_KEY_IDENTIFIER = "fake-access-key"
FAKE_SECRET_ACCESS_KEY = "fake-secret-key"
FAKE_ANTHROPIC_API_KEY = "fake-anthropic-api-key"
FAKE_REGION = "us-east-1"
TRIPWIRE_BASE_URL = "http://127.0.0.1:9"

FAKE_CREDENTIAL_VARIABLES = (
    ("AWS_ACCESS_KEY_ID", FAKE_ACCESS_KEY_IDENTIFIER),
    ("AWS_SECRET_ACCESS_KEY", FAKE_SECRET_ACCESS_KEY),
    ("AWS_REGION", FAKE_REGION),
    ("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_API_KEY),
)

TRIPWIRE_VARIABLES = (
    ("ANTHROPIC_BASE_URL", TRIPWIRE_BASE_URL),
    ("ANTHROPIC_BEDROCK_MANTLE_BASE_URL", TRIPWIRE_BASE_URL),
    ("ANTHROPIC_BEDROCK_BASE_URL", TRIPWIRE_BASE_URL),
    ("AWS_EC2_METADATA_DISABLED", "true"),
    ("NO_PROXY", "127.0.0.1"),
)

REMOVED_VARIABLES = (
    # ---- Anthropic API credential chain (anthropic/lib/credentials/_constants.py) ----
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_PROFILE",
    "ANTHROPIC_CUSTOM_HEADERS",
    "ANTHROPIC_IDENTITY_TOKEN",
    "ANTHROPIC_IDENTITY_TOKEN_FILE",
    "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_ORGANIZATION_ID",
    "ANTHROPIC_SERVICE_ACCOUNT_ID",
    "ANTHROPIC_WORKSPACE_ID",
    "ANTHROPIC_SCOPE",
    # ---- Bedrock API keys (anthropic/lib/bedrock/_mantle.py; see also the prefix) ----
    "ANTHROPIC_AWS_API_KEY",
    # ---- botocore credential chain (credentials.py, configprovider.py) ----
    "AWS_SESSION_TOKEN",
    "AWS_SECURITY_TOKEN",
    "AWS_CREDENTIAL_EXPIRATION",
    "AWS_ACCOUNT_ID",
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "AWS_ROLE_ARN",
    "AWS_ROLE_SESSION_NAME",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE",
    "AWS_CREDENTIAL_FILE",
    # ---- LangSmith tracing switches (langsmith/utils.py) ----
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
)

REMOVED_VARIABLE_PREFIX = "AWS_BEARER_TOKEN_"


# ---- Context manager -------------------------------------------------------------------


@contextmanager
def applied_fake_credentials() -> Iterator[None]:
    """Apply fake credentials and tripwires, hide real ones, and restore everything on exit.

    Yields:
        Nothing; the environment is safe for the duration of the ``with`` block.
    """
    applied_values = {**dict(FAKE_CREDENTIAL_VARIABLES), **dict(TRIPWIRE_VARIABLES)}
    applied_values.update(_nonexistent_configuration_paths())

    removed_names = (*REMOVED_VARIABLES, *_bearer_token_variables())
    touched_names = (*applied_values, *removed_names)
    previous_values = {name: os.environ.get(name) for name in touched_names}

    try:
        # ---- Apply ----------------------------------------------------------------------
        for name, value in applied_values.items():
            os.environ[name] = value

        for name in removed_names:
            os.environ.pop(name, None)

        yield

    finally:
        # ---- Restore --------------------------------------------------------------------
        for name, previous_value in previous_values.items():
            if previous_value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = previous_value


def _nonexistent_configuration_paths() -> dict[str, str]:
    """AWS, boto and Anthropic config paths inside a fresh directory that is never created."""
    absent_directory = Path(tempfile.gettempdir()) / f"base-harness-absent-{uuid.uuid4().hex}"

    return {
        "AWS_CONFIG_FILE": str(absent_directory / "config"),
        "AWS_SHARED_CREDENTIALS_FILE": str(absent_directory / "credentials"),
        "BOTO_CONFIG": str(absent_directory / "boto"),
        "ANTHROPIC_CONFIG_DIR": str(absent_directory / "anthropic"),
    }


def _bearer_token_variables() -> tuple[str, ...]:
    """Every ``AWS_BEARER_TOKEN_*`` variable currently set (botocore reads one per service)."""
    return tuple(name for name in os.environ if name.upper().startswith(REMOVED_VARIABLE_PREFIX))
