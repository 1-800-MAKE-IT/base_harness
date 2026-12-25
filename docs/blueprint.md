# Design decisions

Why the library is built the way it is. `docs/architecture.md` explains how it works,
`src/base_harness/README.md` maps the packages and their layers, and `docs/contracts/` has the
exact API. Change a decision here in the same commit as the code that changes it.

## Agents
| Decision | Reason |
|---|---|
| One simple state per agent. One invocation is one task and gives one validated output; there are no turns. A subagent is a separate compiled graph with its own state. | Agents are building blocks for workflows, not chatbots. |
| One `AgentLoop` serves three thin classes. A gated agent is the same loop plus one node; a supervisor is the same loop plus delegation tools, over any agent. | Composition: the brief's four agents differ only in what is injected. |
| Agents are constructed in code by the composition root, which injects subagents, output models and dependencies. Settings are flat YAML. | No factory, no agent tree to validate, no import strings in configuration. |
| Structured output is an `emit_output` tool with `tool_choice: auto`, plus a reminder when the model stops without calling it. | Current Claude models reject a forced `tool_choice`, and the brief asks for self-healing output. |
| One cap, `max_model_calls`, bounds every self-healing retry. | Separate counters per kind of failure add states, not safety. |
| The gate verifier is one single model call with structured output, once per invocation: no tools, no loop. The eval judge, in contrast, is a `ReactAgent`. | The user's decision. |
| Tool calls run one after another, in call order, without timeouts. | Simple and predictable traces and budgets. |

## Models and providers
| Decision | Reason |
|---|---|
| The official `anthropic` SDK clients sit behind an injected `ModelProvider`; no LangChain chat models. | The Anthropic API and Bedrock share one `messages` resource, so they differ only in construction, credentials, model ids, errors and prices. |
| There is no default provider: every command that calls a model needs a provider config. | No spending on a provider nobody chose. |
| Model ids are neutral outside `providers/`. | One agent YAML runs on either provider. |
| The SDK does the retries. There is no retry loop, refusal fallback or simulation mode of our own. | Out of the box is enough. |
| Prices are part of the provider's settings. A run with a cost cap refuses an unpriced model before calling it. | Prices differ per provider, and a cap that cannot be enforced is not a cap. |
| Two cache breakpoints: the last system block, and the last block of the last message. Tools are sorted by name. | The top-level `cache_control` field fails on bedrock-runtime, and a stable prefix is what makes the cache hit. |
| History is append-only and holds plain Anthropic message dicts. | Edited history invalidates thinking blocks and the cache; plain dicts serialise in every checkpointer. |
| Reminders and gate feedback are user turns or tool results, not system messages. | It works on every Claude model and endpoint. |

## Configuration, errors and running
| Decision | Reason |
|---|---|
| Config is load-and-crash: `yaml.safe_load`, then strict Pydantic validation, with raw errors. | The user's decision: rigid edges, no fault tolerance. |
| Every library error is in one catalogue with a stable code and a hint. | Errors are read by people, by models (as feedback) and by metrics. |
| Overrides, the run budget and the agent path travel in `RunnableConfig` as one frozen `RunContext`. One `RunBudgetLedger` object per run. | The brief's cascade, with a constant `thread_id` and nothing mutated. |
| Prompt versions live in a committed manifest, written by `record` and checked read-only by the pre-commit hook. | A version is tied to its commit, and no hook changes a commit. |
| Metrics are kept per process and per run; a run's part is removed with `finish_run`. | Production needs totals without unbounded memory. |

## What is built from scratch
The error catalogue, the custom types, observability and prompt versioning, because extending
them is the point. Everything else uses what exists: the standard library, Jinja, LangGraph and
its savers, `patch_config`, Pydantic's JSON schemas and the SDK's streaming.
