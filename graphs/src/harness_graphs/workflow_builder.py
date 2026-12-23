"""The three-stage sequential workflow: ``START -> plan -> analyse -> report -> END``.

Contract
--------
Public names:
- ``planner_task``, ``analyst_task`` and ``reporter_task``: the task text each stage's
  agent gets from the state. The analyst reads the plan and the reporter the analysis,
  as indented JSON with sorted keys.
- ``build_sales_analysis_workflow(*, planner, analyst, reporter, checkpointer) ->
  CompiledStateGraph``: one ``agent_workflow_node`` per stage, each storing its agent's
  ``output_json`` under ``plan``, ``analysis`` or ``report``.

The builder takes any ``Agent``: it does not know which agent types it wires.

This module does NOT construct agents or run the workflow (``composition.py`` does).
"""

import json
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from base_harness.agents import Agent, agent_workflow_node
from harness_graphs.workflow_state import SalesAnalysisState

# ---- Tasks ----


def planner_task(state: SalesAnalysisState) -> str:
    """Return the planner's task: the user's question."""
    return f"Question from the user: {state['question']}"


def analyst_task(state: SalesAnalysisState) -> str:
    """Return the analyst's task: the question and the plan."""
    plan = json.dumps(state["plan"], indent=2, sort_keys=True)

    return f"Question: {state['question']}\n\nAnalysis plan (JSON):\n{plan}"


def reporter_task(state: SalesAnalysisState) -> str:
    """Return the reporter's task: the question and the findings."""
    analysis = json.dumps(state["analysis"], indent=2, sort_keys=True)

    return f"Question: {state['question']}\n\nFindings (JSON):\n{analysis}"


# ---- Workflow ----


def build_sales_analysis_workflow(
    *,
    planner: Agent,
    analyst: Agent,
    reporter: Agent,
    checkpointer: BaseCheckpointSaver[str] | None,
) -> CompiledStateGraph[SalesAnalysisState, Any, Any, Any]:
    """Wire the three agents in a row and compile the graph with ``checkpointer``."""
    plan_node = agent_workflow_node(
        planner,
        task_from_state=planner_task,
        update_from_result=lambda result: {"plan": result.output_json},
    )
    analyse_node = agent_workflow_node(
        analyst,
        task_from_state=analyst_task,
        update_from_result=lambda result: {"analysis": result.output_json},
    )
    report_node = agent_workflow_node(
        reporter,
        task_from_state=reporter_task,
        update_from_result=lambda result: {"report": result.output_json},
    )

    graph = StateGraph(SalesAnalysisState)
    graph.add_node("plan", plan_node)
    graph.add_node("analyse", analyse_node)
    graph.add_node("report", report_node)

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "analyse")
    graph.add_edge("analyse", "report")
    graph.add_edge("report", END)

    return graph.compile(checkpointer=checkpointer)
