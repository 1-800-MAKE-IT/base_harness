"""Integration: the root ``conftest.py`` safety net is applied, and its tripwire holds.

Contract under test
-------------------
- For the whole session the environment carries the fake credentials and tripwire base
  URLs of ``applied_fake_credentials``: ``ANTHROPIC_BASE_URL`` and both Bedrock base URL
  variables are ``http://127.0.0.1:9``.
- The real SDK client of every surface, built without ``base_url``, aims at
  ``http://127.0.0.1:9`` and its request fails with ``anthropic.APIConnectionError``
  (nothing listens there): a test that forgets ``base_url`` never reaches a real host.
"""

import os

import anthropic
import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle

from base_harness.testing import ClaudeSurface
from base_harness.testing.environment import TRIPWIRE_BASE_URL

CONNECT_TIMEOUT_SECONDS = 0.5

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock


def client_without_base_url(surface: ClaudeSurface) -> ClaudeClient:
    if surface == ClaudeSurface.ANTHROPIC:
        return AsyncAnthropic(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS)

    if surface == ClaudeSurface.BEDROCK_MANTLE:
        return AsyncAnthropicBedrockMantle(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS)

    return AsyncAnthropicBedrock(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS)


def test_the_session_runs_inside_the_safety_net() -> None:
    for name in (
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_BEDROCK_MANTLE_BASE_URL",
        "ANTHROPIC_BEDROCK_BASE_URL",
    ):
        assert os.environ[name] == TRIPWIRE_BASE_URL


@pytest.mark.parametrize("surface", tuple(ClaudeSurface))
async def test_a_client_without_base_url_hits_the_tripwire(surface: ClaudeSurface) -> None:
    client = client_without_base_url(surface)

    try:
        assert str(client.base_url).rstrip("/") == TRIPWIRE_BASE_URL

        with pytest.raises(anthropic.APIConnectionError):
            await client.messages.create(
                model="claude-opus-5-5", max_tokens=8, messages=[{"role": "user", "content": "x"}]
            )
    finally:
        await client.close()
