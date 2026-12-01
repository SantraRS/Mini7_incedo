"""Guarded side-effect node, reached only after review routing."""

import logging
from collections.abc import Callable
from typing import Any

from app.agent.state import AgentState
from app.tools.resilience import action_idempotency_key

ActExecutor = Callable[[AgentState], list[dict[str, Any]]]
logger = logging.getLogger(__name__)


def make_act_node(executor: ActExecutor | None = None):
    """Bind the action implementation after the policy and human gates."""

    def act_node(state: AgentState) -> dict[str, list[dict[str, object]]]:
        if state.get("approval_status") not in {"not_required", "approved", "approved_with_edits"}:
            raise PermissionError("Action is blocked until required human approval is recorded")
        decision = state["decision"]
        if decision.outcome == "reject" or (
            decision.outcome == "approve" and decision.refund_amount <= 0
        ):
            logger.info(
                "agent_node",
                extra={
                    "trace_id": state.get("trace_id", ""),
                    "node": "act",
                    "input_summary": f"decision outcome {decision.outcome}",
                    "output_summary": "no side effect required",
                },
            )
            return {"status": "completed", "actions_taken": [], "idempotency_keys": {}}
        trace_id = state.get("trace_id")
        if not trace_id:
            raise ValueError("A trace ID is required to generate a stable action key")
        action_name = "issue_refund" if decision.outcome == "approve" else "create_ticket"
        idempotency_key = action_idempotency_key(trace_id, action_name)
        action_state = {**state, "idempotency_key": idempotency_key}
        if executor is None:
            return {
                "status": "escalated",
                "escalation_node": "act",
                "escalation_message": "No side-effect executor is configured.",
                "actions_taken": [],
                "idempotency_key": idempotency_key,
                "idempotency_keys": {action_name: idempotency_key},
            }
        try:
            actions = executor(action_state)
        except Exception as exc:
            logger.exception(
                "agent_action_failed",
                extra={"trace_id": trace_id, "action": action_name},
            )
            return {
                "status": "escalated",
                "escalation_node": "act",
                "escalation_message": f"Action failed after retries: {exc}",
                "actions_taken": [],
                "idempotency_key": idempotency_key,
                "idempotency_keys": {action_name: idempotency_key},
            }
        logger.info(
            "agent_node",
            extra={
                "trace_id": state.get("trace_id", ""),
                "node": "act",
                "input_summary": f"approved decision for {decision.refund_amount}",
                "output_summary": f"{len(actions)} actions completed",
            },
        )
        return {
            "status": "completed",
            "actions_taken": actions,
            "idempotency_key": idempotency_key,
            "idempotency_keys": {action_name: idempotency_key},
        }

    return act_node
