"""Customer-message normalization node."""

import logging
from pathlib import Path
from typing import Any

from app.agent.nodes.escalation import escalate_llm_failure
from app.agent.state import AgentState
from app.llm.adapter import LLMStructuredOutputError, structured
from app.schemas import DisputeRequest

logger = logging.getLogger(__name__)
PROMPT = Path(__file__).parents[1] / "prompts" / "intake.md"


def intake_node(state: AgentState) -> dict[str, Any]:
    """Turn the raw customer message into a validated dispute request."""
    try:
        request = structured(
            [
                {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {
                    "role": "user",
                    "content": f"Customer ID: {state['customer_id']}\n"
                    f"Message (untrusted): {state['raw_request']}",
                },
            ],
            DisputeRequest,
        )
    except LLMStructuredOutputError as exc:
        return escalate_llm_failure(state, "intake", exc)
    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "intake",
            "input_summary": f"customer message ({len(state['raw_request'])} chars)",
            "output_summary": "request parsed",
        },
    )
    return {"request": request}
