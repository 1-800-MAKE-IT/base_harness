"""Socket-level tests for what ``FakeClaudeServer.stop()`` does to connections.

Contract under test
-------------------
- An open keep-alive connection (as the SDK pools them) is not served after
  ``stop()``: the next request on it fails, the policy is not consulted and nothing
  more is recorded.
- ``stop()`` returns promptly even with an idle keep-alive connection open, and leaves
  no handler thread behind: ``threading.active_count()`` returns to its baseline.
- ``stop()`` releases the port: a new connection to it is refused or times out
  instead of being accepted into a dead backlog.
- A request in flight at ``stop()`` fails on the client side even when the policy
  answers afterwards (``close_connections`` shuts its socket down).

Requests go through ``http.client`` and ``socket`` to 127.0.0.1 only.
"""

import http.client
import json
import socket
import threading
import time

import pytest

from base_harness.testing.fake_claude_server import FakeClaudeServer
from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.simulated_policies import ScriptedPolicy
from base_harness.testing.simulated_responses import text_response

PROMPT_STOP_SECONDS = 2.0


def post_message(connection: http.client.HTTPConnection) -> http.client.HTTPResponse:
    body = {"model": "model-a", "messages": [{"role": "user", "content": "hi"}]}
    headers = {"Content-Type": "application/json", "Authorization": "Bearer fake-token"}
    connection.request("POST", "/anthropic/v1/messages", body=json.dumps(body), headers=headers)

    return connection.getresponse()


def test_stop_ends_pooled_connections_and_their_threads() -> None:
    baseline_thread_count = threading.active_count()
    policy = ScriptedPolicy([text_response("served"), text_response("never served")])
    server = FakeClaudeServer(policy).start()
    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)

    first = post_message(connection)
    assert first.status == 200
    first.read()
    assert threading.active_count() > baseline_thread_count

    started = time.monotonic()
    server.stop()
    stop_seconds = time.monotonic() - started

    with pytest.raises((OSError, http.client.HTTPException)):
        post_message(connection).read()
    connection.close()

    assert stop_seconds < PROMPT_STOP_SECONDS
    assert server.journal.count == 1
    assert policy.remaining_count == 1
    assert threading.active_count() == baseline_thread_count


def test_stop_releases_the_port() -> None:
    with FakeClaudeServer(ScriptedPolicy([])) as server:
        old_port = server.port

    with pytest.raises((ConnectionRefusedError, TimeoutError)):
        socket.create_connection(("127.0.0.1", old_port), timeout=0.5).close()


def test_a_request_in_flight_at_stop_fails() -> None:
    policy_entered = threading.Event()
    policy_released = threading.Event()

    def slow_answer(_request: RecordedRequest) -> dict[str, object]:
        policy_entered.set()
        policy_released.wait(timeout=5)
        return text_response("too late")

    server = FakeClaudeServer(ScriptedPolicy([slow_answer])).start()
    connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)

    def stop_while_the_policy_is_answering() -> None:
        policy_entered.wait(timeout=5)
        threading.Timer(0.2, policy_released.set).start()
        server.stop()

    stopper = threading.Thread(target=stop_while_the_policy_is_answering)
    stopper.start()

    with pytest.raises((OSError, http.client.HTTPException)):
        post_message(connection).read()

    stopper.join(timeout=10)
    connection.close()
    assert server.journal.count == 1
