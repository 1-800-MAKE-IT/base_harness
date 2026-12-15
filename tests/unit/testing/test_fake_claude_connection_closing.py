"""Socket-level tests for how keep-alive connections end, one path at a time.

Contract under test
-------------------
- A client closing its keep-alive connection frees the connection's handler thread
  within about 1 s (the handler sees end-of-file; it does not keep polling a dead
  socket until the 30 s idle timeout).
- ``FakeClaudeHttpServer.mark_closing()`` alone, without any socket shutdown, ends an
  idle keep-alive connection and its handler thread within about 1 s, and the next
  request on that connection fails.

The ``SHUT_RDWR`` path of ``close_connections`` is tested on its own in
``test_fake_claude_server_shutdown`` (a request in flight at ``stop()`` fails).
Requests go through ``http.client`` to 127.0.0.1 only.
"""

import http.client
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest

from base_harness.testing.http_exchange import FakeClaudeExchange
from base_harness.testing.http_transport import FakeClaudeHttpServer
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_policies import ScriptedPolicy
from base_harness.testing.simulated_responses import text_response

PROMPT_SECONDS = 1.0


def post_message(connection: http.client.HTTPConnection) -> http.client.HTTPResponse:
    body = {"model": "model-a", "messages": [{"role": "user", "content": "hi"}]}
    headers = {"Content-Type": "application/json", "Authorization": "Bearer fake-token"}
    connection.request("POST", "/anthropic/v1/messages", body=json.dumps(body), headers=headers)

    return connection.getresponse()


def connection_threads() -> set[threading.Thread]:
    return {
        thread
        for thread in threading.enumerate()
        if thread.name.startswith("fake-claude-connection-") and thread.is_alive()
    }


def becomes_true(condition: Callable[[], bool]) -> bool:
    deadline = time.monotonic() + PROMPT_SECONDS
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)

    return condition()


@contextmanager
def serving_http_server() -> Iterator[FakeClaudeHttpServer]:
    """A transport serving two scripted answers; shut down and joined on exit."""
    exchange = FakeClaudeExchange(
        ScriptedPolicy([text_response("first"), text_response("second")]),
        RequestJournal(),
        require_signed_requests=True,
        validate_protocol=True,
        region="us-east-1",
    )
    http_server = FakeClaudeHttpServer(exchange)
    serving_thread = threading.Thread(
        target=http_server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    serving_thread.start()

    try:
        yield http_server
    finally:
        http_server.shutdown()
        http_server.server_close()
        http_server.close_connections(timeout_seconds=5.0)
        serving_thread.join(timeout=5.0)


def test_a_client_closing_its_connection_frees_the_handler_thread() -> None:
    threads_before = connection_threads()

    with serving_http_server() as http_server:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_address[1])
        post_message(connection).read()
        assert connection_threads() - threads_before

        connection.close()

        assert becomes_true(lambda: not connection_threads() - threads_before)


def test_marking_the_server_closing_alone_ends_idle_connections() -> None:
    threads_before = connection_threads()

    with serving_http_server() as http_server:
        connection = http.client.HTTPConnection("127.0.0.1", http_server.server_address[1])
        post_message(connection).read()

        http_server.mark_closing()

        assert becomes_true(lambda: not connection_threads() - threads_before)
        with pytest.raises((OSError, http.client.HTTPException)):
            post_message(connection).read()
        connection.close()
