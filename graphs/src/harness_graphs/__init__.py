"""harness_graphs: an example workflow built from base-harness agents.

Contract
--------
This package demonstrates how the ``base_harness`` agent classes are instantiated,
configured from packaged YAML, composed into a three-stage sequential LangGraph
workflow, and run from a Click CLI (``harness-graphs``). It may import ``base_harness``;
``base_harness`` must never import it, and it must never import ``harness_evals``.

The package re-exports nothing; import its modules directly. See ``README.md``.
"""
