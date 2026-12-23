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

## What is here

| Path | What it holds |
|---|---|
| `src/base_harness/` | The library: four agent types on one loop, tools, skills, prompts, providers, observability |
| `graphs/` | An example three-stage workflow with a CLI (`harness-graphs`) |
| `evals/` | AI-as-a-judge evals of that workflow (`harness-evals`) |

The agents, each ending in Pydantic-validated output:

| Class | What it does |
|---|---|
| `ReactAgent` | Calls tools until it emits its output |
| `GatedReactAgent` | The same, with one verifier call that approves the output or sends feedback |
| `SupervisorAgent` | Delegates to subagents, each of which is a `ReactAgent` or a `GatedReactAgent` |

To build your own workflow, start from `graphs/src/harness_graphs/composition.py`. The design
is in `docs/architecture.md`, the exact API of each package in `docs/contracts/`.

The tests never call a real model. Running either CLI does, and costs money.
