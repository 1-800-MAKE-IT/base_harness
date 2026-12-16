"""Unit tests for the Bedrock preflight against real AWS credential sources.

Contract under test (``providers/bedrock_credentials.py``, through ``BedrockProvider``):
- any failure of the credential chain becomes a value-free ``ModelAuthenticationError``
  at open: a ``credential_process`` that fails with a secret on stderr, or prints
  credentials JSON with trailing junk (whose decoder error would hold the secret). The
  error names only the exception type and chains nothing;
- deferred credentials are resolved at open: an assume-role profile whose STS call is
  refused (a local stub answering AccessDenied) fails the open, not the first request;
- a Bedrock bearer key that is set but empty fails the open on both endpoints, even
  with AWS keys present (the SDK would send it instead of signing).
Profiles live in a temporary ``AWS_CONFIG_FILE``; the only network target is the
127.0.0.1 STS stub. No request is sent to Bedrock.
"""

import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal

import pytest

from base_harness.errors import ModelAuthenticationError
from base_harness.providers import BedrockProvider, BedrockProviderSettings

type Endpoint = Literal["mantle", "runtime"]

SECRET = "FAKE-SECRET-VALUE"
ACCESS_DENIED = (
    b'<ErrorResponse xmlns="https://sts.amazonaws.com/doc/2011-06-15/"><Error>'
    b"<Type>Sender</Type><Code>AccessDenied</Code><Message>denied</Message>"
    b"</Error><RequestId>stub</RequestId></ErrorResponse>"
)
CREDENTIAL_SCRIPTS = {
    "fails-with-secret-on-stderr": f"import sys\nsys.stderr.write('{SECRET}')\nsys.exit(1)\n",
    "prints-json-with-junk": (
        'print(\'{"Version": 1, "AccessKeyId": "AKIAFAKE", '
        f'"SecretAccessKey": "{SECRET}"}} junk\')\n'
    ),
}


def bedrock_settings(
    endpoint: Endpoint = "mantle", *, aws_profile: str | None = None
) -> BedrockProviderSettings:
    return BedrockProviderSettings(
        kind="bedrock",
        aws_region="us-east-1",
        model_identifier_prefix="anthropic.",
        endpoint=endpoint,
        aws_profile=aws_profile,
    )


def use_aws_config(monkeypatch: pytest.MonkeyPatch, path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    monkeypatch.setenv("AWS_CONFIG_FILE", str(path))


class AccessDeniedStsHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        self.send_response(403)
        self.send_header("Content-Type", "text/xml")
        self.send_header("Content-Length", str(len(ACCESS_DENIED)))
        self.end_headers()
        self.wfile.write(ACCESS_DENIED)

    def log_message(self, format: str, *arguments: object) -> None:  # noqa: A002
        del format, arguments


@pytest.fixture
def refusing_sts_address() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), AccessDeniedStsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    yield f"http://127.0.0.1:{server.server_address[1]}"

    server.shutdown()
    server.server_close()


# ---- Value-free failures of the credential chain ----


@pytest.mark.parametrize("script_name", list(CREDENTIAL_SCRIPTS))
async def test_a_failing_credential_process_raises_value_free(
    script_name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    script = tmp_path / "credentials.py"
    script.write_text(CREDENTIAL_SCRIPTS[script_name], encoding="utf-8")
    use_aws_config(
        monkeypatch,
        tmp_path / "config",
        f'[profile tool]\ncredential_process = "{sys.executable}" "{script}"\n',
    )

    with pytest.raises(ModelAuthenticationError) as raised:
        await BedrockProvider(bedrock_settings(aws_profile="tool")).__aenter__()

    assert SECRET not in raised.value.render()
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


# ---- Deferred credentials ----


async def test_a_refused_assume_role_fails_at_open(
    refusing_sts_address: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_aws_config(
        monkeypatch,
        tmp_path / "config",
        "[profile base]\naws_access_key_id = AKIAFAKE\naws_secret_access_key = fake\n"
        "[profile role]\nrole_arn = arn:aws:iam::123456789012:role/test\n"
        "source_profile = base\n",
    )
    monkeypatch.setenv("AWS_ENDPOINT_URL_STS", refusing_sts_address)

    with pytest.raises(ModelAuthenticationError) as raised:
        await BedrockProvider(bedrock_settings(aws_profile="role")).__aenter__()

    assert raised.value.details["failure_type"] == "ClientError"


# ---- Empty bearer key ----


@pytest.mark.parametrize("endpoint", ["mantle", "runtime"])
async def test_an_empty_bearer_key_fails_the_open(
    endpoint: Endpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "")

    with pytest.raises(ModelAuthenticationError, match="set but empty"):
        await BedrockProvider(bedrock_settings(endpoint)).__aenter__()
