"""``FakeClaudeServer``: a real local HTTP server that speaks Claude's wire protocols.

Contract
--------
``FakeClaudeServer(policy, *, require_signed_requests=True, validate_protocol=True,
region="us-east-1")`` replaces only the unreachable model service, on all three
surfaces at once (``claude_surfaces``): the Anthropic API (``AsyncAnthropic``), Bedrock
Mantle (``AsyncAnthropicBedrockMantle``) and bedrock-runtime (``AsyncAnthropicBedrock``).
The real SDK clients, real authentication (Bearer tokens, SigV4 with dummy
credentials), real HTTP, real SSE and real AWS eventstream decoding all run. With
``validate_protocol`` it enforces the Messages protocol like the real API (unanswered
``tool_use``, empty messages, misordered ``tool_result``, ...) on every surface, so agent
history bugs fail tests instead of passing silently.

- Lifecycle: ``start()`` binds ``127.0.0.1:0`` and serves from a daemon thread;
  ``stop()`` is idempotent: it stops accepting, closes the listening socket (new
  connects are refused) and shuts down every open keep-alive connection, so a pooled
  SDK connection fails instead of being served, and no handler thread outlives it.
  Use it as a context manager (``with`` or ``async with``; the async exit stops the
  server in a worker thread so the event loop is never blocked). A server starts at
  most once. ``is_serving()`` is true between ``start()`` and ``stop()`` while the
  serving thread is alive.
- ``base_url_for(surface) -> str``: the base URL to give that surface's client:
  ``http://127.0.0.1:<port>`` for ``anthropic`` and ``bedrock_runtime``,
  ``http://127.0.0.1:<port>/anthropic`` for ``bedrock_mantle``. One server serves all
  three surfaces; each request's surface comes from its path.
- ``journal``: the ``RequestJournal`` of every request and server-side failure;
  ``region``: the SigV4 region the Bedrock surfaces accept.
- Behaviour per request is described in ``http_exchange``: routing by path, 401/403 for
  unauthenticated requests when ``require_signed_requests``, 400 plus a journal flag for
  protocol violations when ``validate_protocol``, the ``policy`` answer as JSON, SSE or
  AWS eventstream, ``request-id: req_fake_<n>`` headers, and HTTP 500 (never a hang) on
  failures. ``region`` is the AWS region SigV4 signatures must be scoped to.

Errors
------
- ``ServerNotStartedError`` when ``base_url_for`` or ``port`` is used before ``start()``.
- ``InvalidSimulationError`` when ``start()`` is called a second time, ``region`` is
  empty, or ``base_url_for`` gets an unknown surface.

Invariants
----------
- Never contacts the network: it only listens on the loopback interface.
"""

import asyncio
import threading
from types import TracebackType
from typing import Self

from base_harness.testing.claude_surfaces import Surface, base_path_for
from base_harness.testing.http_exchange import FakeClaudeExchange
from base_harness.testing.http_transport import FakeClaudeHttpServer
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_policies import SimulatedModelPolicy
from base_harness.testing.testing_errors import InvalidSimulationError, ServerNotStartedError

SHUTDOWN_POLL_INTERVAL_SECONDS = 0.05
THREAD_JOIN_TIMEOUT_SECONDS = 5.0


class FakeClaudeServer:
    """A local Claude service look-alike driven by a ``SimulatedModelPolicy``."""

    def __init__(
        self,
        policy: SimulatedModelPolicy,
        *,
        require_signed_requests: bool = True,
        validate_protocol: bool = True,
        region: str = "us-east-1",
    ) -> None:
        if not region:
            raise InvalidSimulationError("FakeClaudeServer region must not be empty.")

        self._region = region
        self._journal = RequestJournal()
        self._exchange = FakeClaudeExchange(
            policy,
            self._journal,
            require_signed_requests=require_signed_requests,
            validate_protocol=validate_protocol,
            region=region,
        )
        self._lifecycle_lock = threading.Lock()
        self._http_server: FakeClaudeHttpServer | None = None
        self._serving_thread: threading.Thread | None = None
        self._stopped = False

    # ---- Addresses and journal ----------------------------------------------------------

    @property
    def journal(self) -> RequestJournal:
        """Every request that reached the server, and every server-side failure."""
        return self._journal

    @property
    def region(self) -> str:
        """The AWS region SigV4 signatures must be scoped to."""
        return self._region

    def is_serving(self) -> bool:
        """Whether the server is started, not stopped, and its thread is alive.

        A method rather than a property, so type checkers do not narrow it across
        ``start()``/``stop()`` calls.
        """
        serving_thread = self._serving_thread

        return serving_thread is not None and serving_thread.is_alive() and not self._stopped

    @property
    def port(self) -> int:
        """The loopback port the server listens on."""
        http_server = self._http_server
        if http_server is None:
            raise ServerNotStartedError(
                "FakeClaudeServer is not started: use it as a context manager or call start()."
            )

        return int(http_server.server_address[1])

    def base_url_for(self, surface: Surface) -> str:
        """The base URL to give the SDK client of ``surface``."""
        return f"http://127.0.0.1:{self.port}{base_path_for(surface)}"

    # ---- Lifecycle ----------------------------------------------------------------------

    def start(self) -> Self:
        """Bind a free loopback port and start serving in a daemon thread."""
        with self._lifecycle_lock:
            if self._http_server is not None:
                raise InvalidSimulationError("A FakeClaudeServer can only be started once.")

            http_server = FakeClaudeHttpServer(self._exchange)
            serving_thread = threading.Thread(
                target=http_server.serve_forever,
                kwargs={"poll_interval": SHUTDOWN_POLL_INTERVAL_SECONDS},
                name=f"fake-claude-server-{http_server.server_address[1]}",
                daemon=True,
            )
            serving_thread.start()

            self._http_server = http_server
            self._serving_thread = serving_thread

        return self

    def stop(self) -> None:
        """Stop serving and close the socket; calling it again does nothing."""
        with self._lifecycle_lock:
            http_server = self._http_server
            serving_thread = self._serving_thread

            if http_server is None or serving_thread is None or self._stopped:
                return

            self._stopped = True

        http_server.shutdown()
        http_server.server_close()
        http_server.close_connections(timeout_seconds=THREAD_JOIN_TIMEOUT_SECONDS)
        serving_thread.join(timeout=THREAD_JOIN_TIMEOUT_SECONDS)

    # ---- Context managers ---------------------------------------------------------------

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop()

    async def __aenter__(self) -> Self:
        return self.start()

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await asyncio.to_thread(self.stop)
