"""Evidence-gathering plan node."""

import logging
from pathlib import Path
from typing import Any

from app.agent.nodes.escalation import escalate_llm_failure
from app.agent.state import AgentState
from app.llm.adapter import LLMStructuredOutputError, structured
from app.schemas import Plan

logger = logging.getLogger(__name__)
PROMPT = Path(__file__).parents[1] / "prompts" / "planner.md"


def planner_node(state: AgentState) -> dict[str, Any]:
    """Create a typed plan from the normalized request."""
    try:
        plan = structured(
            [
                {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": state["request"].model_dump_json()},
            ],
            Plan,
        )
    except LLMStructuredOutputError as exc:
        return escalate_llm_failure(state, "planner", exc)
    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "planner",
            "input_summary": state["request"].dispute_type,
            "output_summary": f"{len(plan.steps)} plan steps",
        },
    )
    return {"plan": plan}
