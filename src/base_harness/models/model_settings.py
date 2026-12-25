"""Model settings: which Claude model one agent calls, and how each of its requests is shaped.

Contract
--------
Public names (both ``HarnessSettings``: strict, frozen, unknown keys rejected):
- ``PromptCachingSettings``: the two cache breakpoints of every request.
  - ``enabled: bool`` (default ``True``): prompt caching is on by default (the brief).
  - ``time_to_live: Literal["5m", "1h"]`` (default ``"5m"``): the cache lifetime of both
    breakpoints (the system prompt block and the last block of the conversation).
- ``ModelSettings``: one agent's model call settings.
  - ``model_identifier`` (required, ``ModelIdentifierField``): the neutral Claude model
    id, for example ``claude-opus-5-5``; the provider maps it to its wire id.
  - ``max_tokens: int`` (default ``16000``, at least 1): the output token cap per call.
  - ``effort: EffortLevel | None`` (default ``None``): ``None`` sends no effort, so the
    model uses its own default effort.
  - ``thinking: Literal["adaptive", "omitted"]`` (default ``"adaptive"``): ``adaptive``
    sends ``{"type": "adaptive"}``; ``omitted`` sends no thinking field, for models that
    reject adaptive thinking (Claude Haiku 4.5). Models from Claude 5 think either way.
  - ``prompt_caching: PromptCachingSettings`` (default: the defaults above).

Inputs and outputs: built from YAML through ``base_harness.config`` (or in code with
exact types); read by ``request_parameters.build_request_parameters``.

Errors: invalid data fails Pydantic validation (raw ``ValidationError``).

Invariants: each default is written once, here, on its field.

This module does NOT build requests (``request_parameters.py`` does) and does NOT know
providers or prices.
"""

from typing import Literal

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.types import EffortLevel, ModelIdentifierField

# ---- Prompt caching ----


class PromptCachingSettings(HarnessSettings):
    """The cache breakpoints: the system prompt and the last block of the conversation."""

    enabled: bool = Field(default=True, description="Prompt caching is on by default (brief).")
    time_to_live: Literal["5m", "1h"] = Field(
        default="5m", description="Cache lifetime of both breakpoints."
    )


# ---- Model call settings ----


class ModelSettings(HarnessSettings):
    """The model one agent calls and the shape of each of its requests."""

    model_identifier: ModelIdentifierField = Field(
        description="Neutral Claude model id, e.g. claude-opus-5-5."
    )
    max_tokens: int = Field(default=16000, ge=1, description="Output token cap per call.")
    effort: EffortLevel | None = Field(
        default=None, description="None: the model's own default effort."
    )
    thinking: Literal["adaptive", "omitted"] = Field(
        default="adaptive",
        description="adaptive sends {type: adaptive}; omitted sends no thinking field.",
    )
    prompt_caching: PromptCachingSettings = Field(
        default_factory=PromptCachingSettings, description="Cache breakpoints."
    )
