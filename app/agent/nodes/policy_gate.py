"""Bridge validated case facts into the deterministic approval policy."""

import logging

from app.agent.state import AgentState
from app.guardrails.policy_rules import PolicyContext, approval_requirement

logger = logging.getLogger(__name__)


def policy_gate_node(state: AgentState) -> dict[str, object]:
    """Evaluate approval rules without consulting the LLM."""
    facts = dict(state["policy_facts"])
    facts["refund_amount"] = state["decision"].refund_amount
    facts["policies_retrieved"] = len(state.get("retrieved_chunks", []))
    facts["tool_failed"] = bool(state.get("tool_failures", [])) or facts["tool_failed"]
    request = state.get("request")
    facts["fee_adjustment"] = request is not None and request.dispute_type == "fee_reversal"
    report = state.get("verification")
    if report is not None:
        facts["verifier_confidence"] = report.overall_confidence
        facts["verifier_checks_passed"] = all(check.passed for check in report.checks)
    context = PolicyContext(**facts)
    requirement = approval_requirement(context)
    logger.info(
        "agent_node",
        extra={
            "trace_id": state.get("trace_id", ""),
            "node": "policy_gate",
            "input_summary": "evaluated deterministic case facts",
            "output_summary": f"approval_required={requirement.required}",
        },
    )
    return {
        "approval_required": requirement.required,
        "approval_reasons": list(requirement.reasons),
        "approval_status": "pending" if requirement.required else "not_required",
    }
