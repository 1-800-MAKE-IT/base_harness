"""harness_evals: a configurable AI-as-a-judge evaluation CLI.

Contract
--------
This package runs golden datasets through an evaluation target (any async callable,
loaded by ``module:attribute`` import string), scores the outputs with deterministic
checks and Claude-on-Bedrock judges, and writes JSON reports (``harness-evals``).
It may import ``base_harness``. Nothing may import ``harness_evals``: the library and the
example graphs must keep working if this package is deleted.

The package re-exports nothing; import its modules directly. See ``README.md``.
"""
