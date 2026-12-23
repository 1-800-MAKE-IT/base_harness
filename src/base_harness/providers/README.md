# Providers

A `ModelProvider` holds one official `anthropic` SDK client, for the Anthropic API or for Amazon
Bedrock. Nothing outside this package builds a client or knows a Bedrock model id: everywhere else
a model is a neutral id such as `claude-opus-5-5`.

The provider is chosen by its own YAML file, so the same workflow runs on either. Copy one from
`graphs/configs/providers/`.

- **Credentials** never go in the file. They come from the SDK's or AWS's own credential chain.
- **Prices** are listed per model in the file. Without them costs show as unknown, and a run with a
  cost cap refuses to call an unpriced model.
- **Retries and timeouts** are the SDK's own, set in the same file.

Exact API: `docs/contracts/providers.md`.
