# base-harness

Reusable, production-ready agent building blocks in vanilla LangGraph, for Anthropic
Claude models through the Anthropic API or Amazon Bedrock, chosen by the injected
`ModelProvider`; never OpenAI. `anthropic[bedrock]` is a mandatory dependency, so there is
one install path for both providers.

```
uv sync --locked
uv run ruff format && uv run ruff check
uv run python -m mypy
uv run python -m pytest
```

> Work in progress. See `docs/plan.md` for the build plan and `docs/architecture.md` for
> the design. This README is completed in WP11.
