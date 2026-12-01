"""Common typed escalation output for unrecoverable structured LLM failures."""

import logging

from app.agent.state import AgentState
from app.llm.adapter import LLMStructuredOutputError

logger = logging.getLogger(__name__)


def escalate_llm_failure(
    state: AgentState, node: str, error: LLMStructuredOutputError
) -> dict[str, str]:
    """Mark the case for human handling and let the graph end safely."""
    logger.error(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": node,
            "input_summary": "structured LLM output invalid after fallback",
            "output_summary": "escalated to human",
        },
    )
    return {
        "status": "escalated",
        "escalation_node": node,
        "escalation_message": str(error),
    }
