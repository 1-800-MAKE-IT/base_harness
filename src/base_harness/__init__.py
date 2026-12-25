"""base-harness: reusable, production-ready agent building blocks in vanilla LangGraph.

Contract
--------
This top-level package is the public entry point of the library. The library runs
Claude through the Anthropic API or Amazon Bedrock, chosen by the injected
``ModelProvider``, and is a flat set of subpackages in layers (architecture §1), each a
folder of small single-purpose modules:

- ``errors``, ``types``: the central error catalogue (every raised error is a
  ``HarnessError``) and shared custom types (identifiers, token usage, messages).
- ``config``: load-and-crash settings loading (``load_settings``,
  ``load_packaged_settings``, ``validate_yaml_text``, ``validate_settings``),
  ``FrozenMapping`` and the settings bases.
- ``providers``, ``observability``, ``runtime``, ``checkpointing``: the ``ModelProvider``
  seam (Anthropic API and Bedrock; the only package that builds SDK clients), events,
  traces and metrics, the run-context cascade through ``RunnableConfig``, and LangGraph
  checkpointers.
- ``models``, ``prompts``, ``tools``, ``tool_library``: the provider-neutral Claude model
  client, Jinja prompts with versioning (default templates in ``prompt_templates``), the
  tool system and the built-in tools.
- ``skills``: Claude-Code-style skills.
- ``agents``: ``ReactAgent``, ``GatedReactAgent`` and ``SupervisorAgent``.
- ``composition``: ``open_harness``, the composition root.
- ``testing``: a fake Claude server for offline tests (never imported by the library).

Import from the subpackages directly (for example
``from base_harness.agents import ReactAgent``). This module deliberately re-exports
nothing, so importing ``base_harness`` stays cheap and has no side effects.

See ``README.md`` and ``docs/architecture.md`` for the design.
"""

__version__ = "0.1.0"
