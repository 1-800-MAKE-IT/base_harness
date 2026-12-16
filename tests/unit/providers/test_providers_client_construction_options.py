"""Unit tests for ``client_construction_options``: no client retries, explicit timeouts.

Contract under test (``providers/client_construction_options.py``):
- the result always holds ``max_retries=0`` and
  ``timeout=anthropic.Timeout(request_timeout_seconds, connect=connect_timeout_seconds)``;
- ``base_url`` is present when given and left out when ``None``, so the SDK resolves
  the endpoint itself.
The built providers' clients are checked against the fake server in the integration
tests (``test_providers_fake_server_round_trip.py``).
"""

from anthropic import Timeout

from base_harness.providers import TimeoutSettings, client_construction_options

TIMEOUTS = TimeoutSettings(request_timeout_seconds=42.0, connect_timeout_seconds=3.0)


def test_options_always_disable_retries_and_carry_the_timeouts() -> None:
    options = client_construction_options(TIMEOUTS, base_url=None)

    assert options == {"max_retries": 0, "timeout": Timeout(42.0, connect=3.0)}


def test_base_url_is_passed_when_given() -> None:
    options = client_construction_options(TIMEOUTS, base_url="http://127.0.0.1:1")

    assert options.get("base_url") == "http://127.0.0.1:1"
    assert options["max_retries"] == 0
