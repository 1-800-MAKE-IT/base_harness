# Tests

| Folder | What it covers |
|---|---|
| `unit/` | One package at a time, one sharp test per behaviour |
| `integration/` | Real agents and the real SDK against the fake Claude server |
| `architecture/` | Import layers, contract docstrings, the 200-line limit |

The example workflow and the evals have their own tests in `graphs/tests` and `evals/tests`.

`base_harness.testing.FakeClaudeServer` answers with replies you script, records every request and
rejects protocol mistakes. `integration/composition/test_composition_harness.py` is the shortest
complete example.

The root `conftest.py` replaces all credentials with fake ones, so no test can reach a real
provider. Never weaken it. A test that calls `open_harness` or `configure_logging` uses its
`restored_logging` fixture.
