"""Models: the one Claude call wrapper, with its settings, request values and error translation.

Contract
--------
Every agent call to Claude goes through ``ClaudeModelClient.call``: it reserves budget,
builds the request parameters (prompt caching, adaptive thinking, effort, structured
output), streams through the injected provider's SDK client, translates SDK errors into
the error catalogue, records usage and cost, emits events and turns bad stop reasons
into errors.

This package re-exports exactly, from its modules:
- ``model_settings.py``: ``PromptCachingSettings`` and ``ModelSettings``;
- ``model_request.py``: ``ModelRequest`` and ``ModelResponse``;
- ``request_parameters.py``: ``build_request_parameters``;
- ``error_translation.py``: ``translate_model_error``;
- ``model_client.py``: ``ClaudeModelClient``.

Layer 3: it imports ``errors``, ``types``, ``config``, ``runtime``, ``observability``,
``providers`` and ``anthropic`` (types and exceptions only). It never constructs an SDK
client and never retries: the provider owns its client, and the SDK does the retries.
"""

from base_harness.models.error_translation import translate_model_error
from base_harness.models.model_client import ClaudeModelClient
from base_harness.models.model_request import ModelRequest, ModelResponse
from base_harness.models.model_settings import ModelSettings, PromptCachingSettings
from base_harness.models.request_parameters import build_request_parameters

__all__ = [
    "ClaudeModelClient",
    "ModelRequest",
    "ModelResponse",
    "ModelSettings",
    "PromptCachingSettings",
    "build_request_parameters",
    "translate_model_error",
]
