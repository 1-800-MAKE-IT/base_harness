"""Fixtures for the fake Claude integration tests: real SDK clients over real HTTP.

Contract
--------
- ``client_for``: a factory ``(server, surface) -> client`` building the real SDK client
  of ``surface`` aimed at ``server.base_url_for(surface)``, with ``max_retries=0`` and a
  10 second timeout:
  - ``"anthropic"``: ``AsyncAnthropic`` (the fake ``ANTHROPIC_API_KEY``, sent as
    ``Authorization: Bearer``);
  - ``"bedrock_mantle"``: ``AsyncAnthropicBedrockMantle``, region ``us-east-1``,
    SigV4 with the dummy AWS keys;
  - ``"bedrock_runtime"``: ``AsyncAnthropicBedrock``, the same region and signing.
  Tests that need other options use ``client.with_options(...)`` or build their own
  client. Every client built is closed after the test.

Credentials come from the root ``conftest.py`` safety net (``applied_fake_credentials``),
which is applied for the whole session. Only 127.0.0.1 is ever contacted: every client
gets an explicit fake-server base URL.
"""

from collections.abc import AsyncIterator, Callable

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle

from base_harness.testing import ClaudeSurface, FakeClaudeServer

CLIENT_TIMEOUT_SECONDS = 10.0
CLIENT_REGION = "us-east-1"

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, ClaudeSurface], ClaudeClient]


def build_client(server: FakeClaudeServer, surface: ClaudeSurface) -> ClaudeClient:
    """The real SDK client of ``surface``, aimed at ``server``."""
    base_url = server.base_url_for(surface)

    if surface == ClaudeSurface.ANTHROPIC:
        return AsyncAnthropic(base_url=base_url, max_retries=0, timeout=CLIENT_TIMEOUT_SECONDS)

    if surface == ClaudeSurface.BEDROCK_MANTLE:
        return AsyncAnthropicBedrockMantle(
            base_url=base_url,
            aws_region=CLIENT_REGION,
            max_retries=0,
            timeout=CLIENT_TIMEOUT_SECONDS,
        )

    return AsyncAnthropicBedrock(
        base_url=base_url,
        aws_region=CLIENT_REGION,
        max_retries=0,
        timeout=CLIENT_TIMEOUT_SECONDS,
    )


@pytest.fixture
async def client_for() -> AsyncIterator[ClientFactory]:
    """Build real SDK clients aimed at a fake server; close them afterwards."""
    clients: list[ClaudeClient] = []

    def build(server: FakeClaudeServer, surface: ClaudeSurface) -> ClaudeClient:
        client = build_client(server, surface)
        clients.append(client)

        return client

    yield build

    for client in clients:
        await client.close()
