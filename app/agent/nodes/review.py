"""Human review interrupt and resume validation."""

import logging

from langgraph.types import interrupt

from app.agent.state import AgentState
from app.schemas import HumanReview

logger = logging.getLogger(__name__)


def review_node(state: AgentState) -> dict[str, object]:
    """Pause risky cases and validate the human's approve/edit/reject response."""
    if not state["approval_required"]:
        logger.info(
            "agent_node",
            extra={
                "trace_id": state.get("trace_id", ""),
                "node": "review",
                "input_summary": "approval not required",
                "output_summary": "continued without human pause",
            },
        )
        return {"approval_status": "not_required", "review_action": "approve"}

    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "review",
            "input_summary": f"approval reasons: {len(state['approval_reasons'])}",
            "output_summary": "paused for human review",
        },
    )
    response = interrupt(
        {
            "trace_id": state.get("trace_id", ""),
            "approval_reasons": state["approval_reasons"],
            "decision": state["decision"].model_dump(mode="json"),
            "verification": state.get("verification"),
            "retrieved_chunks": state.get("retrieved_chunks", []),
            "tool_results": state.get("tool_results", []),
        }
    )
    review = HumanReview.model_validate(response)
    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "review",
            "input_summary": "human review response",
            "output_summary": review.action,
        },
    )
    if review.action == "edit":
        if review.decision is None:
            raise ValueError("An edited review must include a decision")
        return {
            "decision": review.decision,
            "approval_status": "approved_with_edits",
            "review_action": review.action,
        }
    return {
        "approval_status": "approved" if review.action == "approve" else "rejected",
        "review_action": review.action,
    }
