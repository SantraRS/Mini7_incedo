"""Planned evidence lookup node."""

import logging
from collections.abc import Callable
from typing import Any

from app.agent.state import AgentState
from app.schemas import PlanStep

Executor = Callable[[PlanStep, AgentState], dict[str, Any] | None]
logger = logging.getLogger(__name__)


def make_execute_node(executor: Executor):
    """Bind the current tool execution implementation to a graph node."""

    def execute_node(state: AgentState) -> dict[str, list[dict[str, object]]]:
        results: list[dict[str, object]] = []
        failures: list[dict[str, object]] = []
        for step in state["plan"].steps:
            try:
                result = executor(step, state)
                if result is not None:
                    results.append(result)
            except Exception as exc:
                failure = {
                    "result_id": f"tool-failure-{len(failures) + 1}",
                    "tool_name": step.tool_or_action,
                    "error": str(exc),
                }
                failures.append(failure)
                results.append(failure)
        logger.info(
            "agent_node",
            extra={
                "trace_id": state.get("trace_id", ""),
                "node": "execute",
                "input_summary": f"{len(state['plan'].steps)} plan steps",
                "output_summary": (
                    f"{len(results) - len(failures)} results, {len(failures)} failures"
                ),
            },
        )
        return {"tool_results": results, "tool_failures": failures}

    return execute_node
