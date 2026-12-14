"""base-harness: reusable, production-ready agent building blocks in vanilla LangGraph.

Contract
--------
This top-level package is the public entry point of the library. The library targets
Anthropic Claude models served by Amazon Bedrock and is organised as a flat set of
subpackages, each a folder of small single-purpose modules:

- ``errors``: the central error catalogue (every raised error is a ``HarnessError``).
- ``types``: shared custom types (identifiers, token usage, message helpers).
- ``config``: YAML loading, environment interpolation and the frozen settings base.
- ``observability``, ``runtime``, ``checkpointing``: events, traces, metrics,
  run-context cascade through ``RunnableConfig``, and LangGraph checkpointers.
- ``models``, ``prompts``, ``tools``, ``tool_library``: the Bedrock model client,
  Jinja prompts with versioning, the tool system and the built-in tools.
- ``skills``, ``structured_output``: Claude-Code-style skills and self-healing output.
- ``agents``: ``ReactAgent``, ``GatedReactAgent`` and ``SupervisorAgent``.
- ``composition``: reusable wiring that builds all of the above from YAML.
- ``testing``: a fake Bedrock server for offline tests (never imported by the core).

Import from the subpackages directly (for example
``from base_harness.agents import ReactAgent``). This module deliberately re-exports
nothing, so importing ``base_harness`` stays cheap and has no side effects.

See ``README.md`` and ``docs/architecture.md`` for the design.
"""

__version__ = "0.1.0"
