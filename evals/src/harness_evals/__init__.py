"""harness_evals: AI-as-a-judge evals of the example workflow.

Contract
--------
This package runs a golden dataset through the example workflow, scores each report with a
judge agent and writes a JSON report (``harness-evals``). It imports ``base_harness`` and
``harness_graphs``. Nothing may import ``harness_evals``: the library and the example
graphs must keep working if this package is deleted.

The package re-exports nothing; import its modules directly. See ``README.md``.
"""
