"""LangGraph state passed between dispute-resolution nodes."""

from typing import TypedDict

from app.schemas import Decision, DisputeRequest, Plan, VerificationReport


class AgentState(TypedDict, total=False):
    """Serializable values accumulated during one dispute run."""

    trace_id: str
    customer_id: str
    raw_request: str
    request: DisputeRequest
    plan: Plan
    retrieved_chunks: list[dict[str, str]]
    tool_results: list[dict[str, object]]
    tool_failures: list[dict[str, object]]
    decision: Decision
    policy_facts: dict[str, object]
    approval_required: bool
    approval_reasons: list[str]
    approval_status: str
    review_action: str
    actions_taken: list[dict[str, object]]
    idempotency_key: str
    idempotency_keys: dict[str, str]
    status: str
    escalation_node: str
    escalation_message: str
    verification: VerificationReport
