"""``FakeClaudeServer``: a local HTTP server that the real SDK clients talk to as if to Claude.

Contract
--------
``FakeClaudeServer(policy, *, validate_protocol=True)`` replaces only the unreachable
model service, on all three surfaces at once (``ClaudeSurface``): the Anthropic API,
Bedrock Mantle and bedrock-runtime. The real SDK clients, real HTTP, real SSE and real
AWS eventstream decoding all run against it.

- ``__init__`` creates the ``RequestJournal`` and stores the policy and the flag.
- ``__enter__`` builds a ``FakeClaudeHttpServer`` (``request_handler``) on
  ``127.0.0.1`` and a free port, then runs its ``serve_forever(poll_interval=0.05)`` on
  a daemon thread, so an exit waits about 50 ms instead of the default 0.5 s.
- ``__exit__`` calls ``shutdown()``, then ``server_close()``, then joins the thread.
- ``journal``: every request that reached the server, and every failure it flagged.
- ``port``: the bound port (``server_address[1]``).
- ``base_url_for(surface)``: the base URL to give that surface's client
  (``claude_surfaces.base_url_for``).
- ``validate_protocol=False`` exists only to test the validators' own failure paths.

Errors
------
- No checks of its own: reading ``port`` (or ``base_url_for``) before ``__enter__``
  fails with the raw ``AttributeError``.

Invariants
----------
- Never contacts the network: it only listens on the loopback interface.
- Handler threads are daemon threads and are not joined: one may still serve an open
  keep-alive connection briefly after ``__exit__``, until its client closes it. Joining
  them would deadlock on such a connection.
"""

import threading
from typing import Self

from base_harness.testing import claude_surfaces
from base_harness.testing.claude_surfaces import ClaudeSurface
from base_harness.testing.request_handler import FakeClaudeHttpServer
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_policies import SimulatedModelPolicy

SHUTDOWN_POLL_INTERVAL_SECONDS = 0.05


class FakeClaudeServer:
    """A local Claude service look-alike, driven by a ``SimulatedModelPolicy``."""

    # Set by ``__enter__``; reading them earlier raises ``AttributeError``.
    _http_server: FakeClaudeHttpServer
    _serving_thread: threading.Thread

    def __init__(self, policy: SimulatedModelPolicy, *, validate_protocol: bool = True) -> None:
        self._policy = policy
        self._validate_protocol = validate_protocol
        self._journal = RequestJournal()

    # ---- Lifecycle ----------------------------------------------------------------------

    def __enter__(self) -> Self:
        self._http_server = FakeClaudeHttpServer(
            self._policy, self._journal, validate_protocol=self._validate_protocol
        )
        self._serving_thread = threading.Thread(
            target=self._http_server.serve_forever,
            kwargs={"poll_interval": SHUTDOWN_POLL_INTERVAL_SECONDS},
            daemon=True,
        )
        self._serving_thread.start()

        return self

    def __exit__(self, *exception_details: object) -> None:
        self._http_server.shutdown()
        self._http_server.server_close()
        self._serving_thread.join()

    # ---- Journal and addresses ----------------------------------------------------------

    @property
    def journal(self) -> RequestJournal:
        """Every request that reached the server, and every failure it flagged."""
        return self._journal

    @property
    def port(self) -> int:
        """The loopback port the server listens on."""
        return self._http_server.server_address[1]

    def base_url_for(self, surface: ClaudeSurface) -> str:
        """The base URL to give the SDK client of ``surface``."""
        return claude_surfaces.base_url_for(surface, self.port)
