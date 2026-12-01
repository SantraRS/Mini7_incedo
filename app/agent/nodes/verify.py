"""Decision verification node."""

import logging

from app.agent.state import AgentState
from app.config import get_settings
from app.guardrails.groundedness import assess_groundedness
from app.guardrails.verifier import verify_decision
from app.llm.adapter import LLMStructuredOutputError

logger = logging.getLogger(__name__)


def verify_node(state: AgentState) -> dict[str, object]:
    """Run deterministic grounding checks on the proposed decision."""
    report = verify_decision(
        state["decision"],
        state["request"],
        state.get("retrieved_chunks", []),
        state.get("tool_results", []),
    )
    if get_settings().llm_groundedness_enabled:
        try:
            groundedness = assess_groundedness(
                state["decision"],
                state.get("retrieved_chunks", []),
                state.get("tool_results", []),
            )
            report = report.model_copy(update={"groundedness": groundedness})
        except LLMStructuredOutputError as exc:
            logger.warning(
                "groundedness_check_failed",
                extra={"trace_id": state.get("trace_id", ""), "error": str(exc)},
            )
    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "verify",
            "input_summary": (
                f"{len(state.get('retrieved_chunks', []))} policy chunks, "
                f"{len(state.get('tool_results', []))} tool results"
            ),
            "output_summary": (
                f"{sum(check.passed for check in report.checks)}/{len(report.checks)} checks passed"
            ),
        },
    )
    return {"verification": report}
