"""Evidence-based decision proposal node."""

import logging
from pathlib import Path
from typing import Any

from app.agent.nodes.escalation import escalate_llm_failure
from app.agent.state import AgentState
from app.llm.adapter import LLMStructuredOutputError, structured
from app.schemas import Decision

logger = logging.getLogger(__name__)
PROMPT = Path(__file__).parents[1] / "prompts" / "decision.md"


def decide_node(state: AgentState) -> dict[str, Any]:
    """Propose a typed outcome using only the gathered evidence."""
    evidence = {
        "request": state["request"].model_dump(mode="json"),
        "policy_chunks": state.get("retrieved_chunks", []),
        "tool_results": state.get("tool_results", []),
    }
    try:
        decision = structured(
            [
                {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": str(evidence)},
            ],
            Decision,
        )
    except LLMStructuredOutputError as exc:
        return escalate_llm_failure(state, "decide", exc)
    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "decide",
            "input_summary": (
                f"{len(evidence['policy_chunks'])} policy chunks, "
                f"{len(evidence['tool_results'])} tool results"
            ),
            "output_summary": decision.outcome,
        },
    )
    return {"decision": decision}
