"""Unit tests for ``request_routing`` and the path helpers of ``claude_surfaces``.

Contract under test
-------------------
- ``resolve_route`` tells the surfaces apart by path only: ``/v1/messages[...]`` is
  ``anthropic``, ``/anthropic/v1/messages[...]`` is ``bedrock_mantle``, and
  ``/model/{model}/invoke`` and ``/model/{model}/invoke-with-response-stream`` are
  ``bedrock_runtime`` ``messages``; other methods and other paths (including near
  misses of each surface's paths) get 404 rejections that point at
  ``server.base_url_for(surface)``.
- ``base_path_for`` gives each surface's base path and refuses unknown surfaces;
  ``split_runtime_path`` URL-decodes the model id and keeps the operation.

Authentication is tested in ``test_fake_claude_request_authorization``.

These tests are pure: no server, no SDK.
"""

import pytest

from base_harness.testing import InvalidSimulationError, Surface
from base_harness.testing.claude_surfaces import RuntimePath, base_path_for, split_runtime_path
from base_harness.testing.request_routing import FakeRoute, RouteRejection, resolve_route

# ---- Routing --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "expected_route"),
    [
        ("/v1/messages", FakeRoute(surface="anthropic", operation="messages")),
        ("/v1/messages/count_tokens", FakeRoute(surface="anthropic", operation="count_tokens")),
        ("/anthropic/v1/messages", FakeRoute(surface="bedrock_mantle", operation="messages")),
        (
            "/anthropic/v1/messages/count_tokens",
            FakeRoute(surface="bedrock_mantle", operation="count_tokens"),
        ),
        (
            "/model/anthropic.claude-opus-5-5-v1:0/invoke",
            FakeRoute(surface="bedrock_runtime", operation="messages"),
        ),
        (
            "/model/anthropic.claude-opus-5-5-v1%3A0/invoke-with-response-stream",
            FakeRoute(surface="bedrock_runtime", operation="messages"),
        ),
    ],
)
def test_supported_routes(path: str, expected_route: FakeRoute) -> None:
    assert resolve_route("POST", path) == expected_route


@pytest.mark.parametrize(
    ("method", "path", "expected_fragment"),
    [
        ("GET", "/v1/messages", "only serves POST"),
        ("POST", "/v1/messages/batches", "No fake Claude route"),
        ("POST", "/anthropicx/v1/messages", "No fake Claude route"),
        ("POST", "/model/some-model/converse", "No fake Claude route"),
        ("POST", "/model//invoke", "No fake Claude route"),
    ],
)
def test_unsupported_routes_are_rejected_with_404(
    method: str, path: str, expected_fragment: str
) -> None:
    rejection = resolve_route(method, path)

    assert isinstance(rejection, RouteRejection)
    assert rejection.status == 404
    assert rejection.error_type == "not_found_error"
    assert expected_fragment in rejection.message
    assert "server.base_url_for(surface)" in rejection.message


# ---- Surface paths ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("surface", "expected_base_path"),
    [("anthropic", ""), ("bedrock_mantle", "/anthropic"), ("bedrock_runtime", "")],
)
def test_base_path_for_each_surface(surface: Surface, expected_base_path: str) -> None:
    assert base_path_for(surface) == expected_base_path


def test_an_unknown_surface_is_refused() -> None:
    with pytest.raises(InvalidSimulationError, match="anthropic, bedrock_mantle"):
        base_path_for("vertex")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/model/us.anthropic.claude%3Av1/invoke", RuntimePath("us.anthropic.claude:v1", "invoke")),
        (
            "/model/arn%3Aaws%2Fprofile/invoke-with-response-stream",
            RuntimePath("arn:aws/profile", "invoke-with-response-stream"),
        ),
        ("/model/some-model", None),
        ("/model//invoke", None),
        ("/v1/messages", None),
    ],
)
def test_split_runtime_path(path: str, expected: RuntimePath | None) -> None:
    assert split_runtime_path(path) == expected
