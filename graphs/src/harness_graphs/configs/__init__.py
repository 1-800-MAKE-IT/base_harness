"""Packaged configs of the example workflow, read with ``load_packaged_settings``.

Contract
--------
- ``sales_analysis.yaml`` is one ``harness_graphs.workflow_settings.WorkflowSettings``
  document: the runtime and every agent of the workflow.

This package holds data only. It is a package so that ``importlib.resources`` finds its
files by name; provider configs are repository files, named on the command line.
"""
