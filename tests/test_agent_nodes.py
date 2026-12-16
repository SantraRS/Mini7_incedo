"""Failure handling for tool execution and guarded actions."""

import pytest
from pydantic import ValidationError

from app.agent.nodes.act import make_act_node
from app.agent.nodes.execute import make_execute_node
from app.schemas import Decision, Plan, PlanStep


def test_execute_node_records_tool_failure_instead_of_raising() -> None:
    node = make_execute_node(lambda step, state: (_ for _ in ()).throw(TimeoutError("upstream")))

    result = node(
        {
            "trace_id": "trace-tool-fail",
            "plan": Plan(steps=[PlanStep(tool_or_action="get_customer", reason="Look up account")]),
        }
    )

    assert result["tool_failures"][0]["tool_name"] == "get_customer"
    assert "upstream" in result["tool_failures"][0]["error"]


def test_act_node_escalates_after_action_failure_with_stable_key() -> None:
    def fail_action(state):
        raise TimeoutError("refund API unavailable")

    node = make_act_node(fail_action)
    state = {
        "trace_id": "trace-action-fail",
        "decision": Decision(
            outcome="approve",
            refund_amount=200,
            rationale="Evidence supports reversal",
            citations=["POL-DUP-2.1"],
            confidence=1,
        ),
        "approval_status": "approved",
    }

    result = node(state)

    assert result["status"] == "escalated"
    assert "refund API unavailable" in result["escalation_message"]
    assert result["idempotency_key"].startswith("dispute-")


def test_plan_steps_allow_only_known_read_tools() -> None:
    assert PlanStep(tool_or_action="get_transactions", reason="Verify the charge")

    with pytest.raises(ValidationError):
        PlanStep(tool_or_action="Retrieve transaction history", reason="Find the charge")
