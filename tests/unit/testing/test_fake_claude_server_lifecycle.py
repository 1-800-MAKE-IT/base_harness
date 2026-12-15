"""Socket-level tests for ``FakeClaudeServer`` and ``http_transport`` (no SDK).

Contract under test
-------------------
- Addresses: ``base_url_for(surface)`` is ``http://127.0.0.1:<port>`` for
  ``anthropic`` and ``bedrock_runtime`` and ``http://127.0.0.1:<port>/anthropic`` for
  ``bedrock_mantle``; asking before ``start()`` raises ``ServerNotStartedError``, and
  an unknown surface raises ``InvalidSimulationError``.
- Lifecycle: a server starts once (a second ``start()`` raises
  ``InvalidSimulationError``), ``stop()`` is idempotent, and both the sync and the async
  context managers start and stop it.
- Transport: HTTP/1.1 keep-alive serves several requests on one connection, plain
  replies carry ``content-length``, SSE replies are ``transfer-encoding: chunked``, and
  unknown routes get a JSON 404 with a ``request-id`` header. A declared
  ``Content-Length`` over the size limit is answered 413 at once, without reading the
  body, and the connection is closed.

What ``stop()`` does to open connections is tested in
``test_fake_claude_server_shutdown``. Requests go through ``http.client`` to 127.0.0.1.
"""

import http.client
import json
import socket

import pytest

from base_harness.testing.fake_claude_server import FakeClaudeServer
from base_harness.testing.simulated_policies import ScriptedPolicy
from base_harness.testing.simulated_responses import text_response
from base_harness.testing.testing_errors import InvalidSimulationError, ServerNotStartedError


def valid_body(**extra: object) -> dict[str, object]:
    return {"model": "model-a", "messages": [{"role": "user", "content": "hi"}], **extra}


def post_json(
    connection: http.client.HTTPConnection, path: str, body: dict[str, object]
) -> http.client.HTTPResponse:
    headers = {"Content-Type": "application/json", "Authorization": "Bearer fake-token"}
    connection.request("POST", path, body=json.dumps(body), headers=headers)

    return connection.getresponse()


def test_addresses_require_a_started_server() -> None:
    server = FakeClaudeServer(ScriptedPolicy([]))

    with pytest.raises(ServerNotStartedError):
        server.base_url_for("anthropic")

    with pytest.raises(ServerNotStartedError):
        _ = server.port


def test_lifecycle_and_addresses() -> None:
    server = FakeClaudeServer(ScriptedPolicy([]))
    assert not server.is_serving()

    with server:
        assert server.is_serving()
        assert server.port > 0
        origin = f"http://127.0.0.1:{server.port}"
        assert server.base_url_for("anthropic") == origin
        assert server.base_url_for("bedrock_mantle") == f"{origin}/anthropic"
        assert server.base_url_for("bedrock_runtime") == origin

        with pytest.raises(InvalidSimulationError, match="Unknown surface"):
            server.base_url_for("vertex")  # type: ignore[arg-type]

        with pytest.raises(InvalidSimulationError, match="only be started once"):
            server.start()

    assert not server.is_serving()
    server.stop()
    assert not server.is_serving()


def test_empty_region_is_rejected() -> None:
    with pytest.raises(InvalidSimulationError, match="region"):
        FakeClaudeServer(ScriptedPolicy([]), region="")


async def test_async_context_manager_starts_and_stops() -> None:
    server = FakeClaudeServer(ScriptedPolicy([]))

    async with server:
        assert server.is_serving()

    assert not server.is_serving()


def test_keep_alive_plain_and_chunked_replies() -> None:
    policy = ScriptedPolicy([text_response("plain"), text_response("streamed")])

    with FakeClaudeServer(policy) as server:
        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)

        plain = post_json(connection, "/anthropic/v1/messages", valid_body())
        plain_body = json.loads(plain.read())
        assert plain.status == 200
        assert plain.getheader("content-length") is not None
        assert plain.getheader("request-id") == "req_fake_1"
        assert plain_body["content"] == [{"type": "text", "text": "plain"}]

        streamed = post_json(connection, "/anthropic/v1/messages", valid_body(stream=True))
        streamed_text = streamed.read().decode("utf-8")
        assert streamed.status == 200
        assert streamed.getheader("transfer-encoding") == "chunked"
        assert streamed_text.startswith("event: message_start\n")
        assert streamed_text.endswith('event: message_stop\ndata: {"type":"message_stop"}\n\n')

        connection.close()

        assert server.journal.count == 2


def test_unknown_route_gets_a_json_404() -> None:
    with FakeClaudeServer(ScriptedPolicy([])) as server:
        connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
        connection.request("GET", "/health")
        response = connection.getresponse()
        body = json.loads(response.read())
        connection.close()

    assert response.status == 404
    assert response.getheader("request-id") == "req_fake_1"
    assert body["error"]["type"] == "not_found_error"


def test_an_oversized_declared_body_gets_413_without_being_read() -> None:
    request_head = (
        b"POST /anthropic/v1/messages HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        b"Authorization: Bearer fake-token\r\nContent-Type: application/json\r\n"
        b"Content-Length: 40000000\r\n\r\n"
    )

    with FakeClaudeServer(ScriptedPolicy([])) as server:
        with socket.create_connection(("127.0.0.1", server.port), timeout=5) as client:
            client.sendall(request_head)
            received = b""
            while chunk := client.recv(65536):
                received += chunk

        assert received.startswith(b"HTTP/1.1 413")
        assert b"request_too_large" in received
        assert server.journal.failures()[0].kind == "protocol_violation"
