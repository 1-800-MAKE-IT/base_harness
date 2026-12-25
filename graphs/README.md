# base-harness-graphs

An example three-stage LangGraph workflow built from `base-harness` agents. It answers a
question about a small sales database:

| Stage | Agent |
|---|---|
| plan | `ReactAgent` |
| analyse | `SupervisorAgent` over a `ReactAgent` subagent with the `sqlite_query` tool and a skill |
| report | `GatedReactAgent`: one verifier call reviews the report before it is accepted |

Give your provider's credentials first: a profile (`ant auth login`, or an AWS profile), or
`ANTHROPIC_API_KEY` (or the AWS variables) in your shell.

```
uv sync --locked
uv run harness-graphs create-sample-database sales.sqlite
uv run harness-graphs run "Which region sold the most units?" --provider-config graphs/configs/providers/anthropic.yaml --database sales.sqlite
```

`run` calls the real model and costs money. Use `bedrock.yaml` for Amazon Bedrock. `--model`
overrides the model of every agent for one run.

Start reading at `src/harness_graphs/composition.py` (the agents, built in code), then
`configs/sales_analysis.yaml` (their settings).
