"""Integration: the safety net in fresh processes, where no boto3 session is cached yet.

Contract under test
-------------------
- A fresh Python process whose environment names missing AWS profiles
  (``AWS_DEFAULT_PROFILE``, ``AWS_PROFILE``) and carries a Bedrock bearer token
  (``AWS_BEARER_TOKEN_BEDROCK``) still signs SigV4 requests with the dummy keys once
  ``applied_fake_credentials`` is applied: botocore never sees the profiles
  (``ProfileNotFound``) and the SDK never switches to the bearer token. A fresh process
  is needed because the SDK caches its boto3 session per process.
- A live session (``BASE_HARNESS_LIVE_TESTS=1``) deselects every test without the
  ``live`` marker, so no offline test can run outside the safety net (checked with
  ``--collect-only``: nothing runs).

Both run ``sys.executable`` with only the loopback interface ever contacted.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PROCESS_TIMEOUT_SECONDS = 120

SIGNING_SCRIPT = """
import asyncio

from anthropic import AsyncAnthropicBedrockMantle

from base_harness.testing import (
    ClaudeSurface, FakeClaudeServer, ScriptedPolicy, applied_fake_credentials, text_reply,
)


async def main() -> None:
    with applied_fake_credentials():
        with FakeClaudeServer(ScriptedPolicy([text_reply("signed")])) as server:
            client = AsyncAnthropicBedrockMantle(
                base_url=server.base_url_for(ClaudeSurface.BEDROCK_MANTLE),
                aws_region="us-east-1",
                max_retries=0,
                timeout=10,
            )
            message = await client.messages.create(
                model="anthropic.claude-opus-5-5",
                max_tokens=8,
                messages=[{"role": "user", "content": "x"}],
            )
            await client.close()

    assert server.journal.requests[-1].headers["authorization"].startswith("AWS4-HMAC-SHA256")
    assert message.content[0].text == "signed"


asyncio.run(main())
"""


def run_python(
    arguments: list[str], extra_environment: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *arguments],
        cwd=REPOSITORY_ROOT,
        env={**os.environ, **extra_environment},
        capture_output=True,
        text=True,
        timeout=PROCESS_TIMEOUT_SECONDS,
        check=False,
    )


@pytest.mark.slow
def test_missing_profiles_and_bearer_tokens_do_not_reach_the_sdk() -> None:
    completed = run_python(
        ["-c", SIGNING_SCRIPT],
        {
            "AWS_DEFAULT_PROFILE": "base-harness-missing-profile",
            "AWS_PROFILE": "base-harness-missing-profile",
            "AWS_BEARER_TOKEN_BEDROCK": "placeholder-bearer-token",
        },
    )

    assert completed.returncode == 0, completed.stderr[-2000:]


@pytest.mark.slow
def test_a_live_session_deselects_every_offline_test() -> None:
    this_file = str(Path(__file__).relative_to(REPOSITORY_ROOT))

    completed = run_python(
        ["-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", this_file],
        {"BASE_HARNESS_LIVE_TESTS": "1"},
    )

    assert "2 deselected" in completed.stdout, completed.stdout[-2000:]
    assert "test_missing_profiles" not in completed.stdout
