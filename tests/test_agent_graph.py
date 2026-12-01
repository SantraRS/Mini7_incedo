"""Offline coverage for the M2.1 analysis graph."""

from datetime import date, timedelta

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agent.graph import build_graph
from app.llm.adapter import FakeLLM, set_fake_client
from app.rag.retriever import PolicyChunk


def test_graph_runs_all_analysis_nodes_with_fake_llm(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    from app.config import get_settings

    get_settings.cache_clear()
    txn_date = (date.today() - timedelta(days=1)).isoformat()
    set_fake_client(
        FakeLLM(
            [
                '{"customer_id":"C-1","dispute_type":"duplicate_charge",'
                    f'"merchant":"Corner Shop","amount":25,"txn_date":"{txn_date}",'
                '"description":"Duplicate charge","urgency":"normal"}',
                '{"steps":[{"tool_or_action":"get_transactions","reason":"Check charge"}]}',
                '{"outcome":"approve","refund_amount":25,"rationale":"Duplicate charge found",'
                '"citations":["POL-DUP-1.1","TX-1"],"confidence":0.9}',
            ]
        )
    )
    executed: list[str] = []

    def retrieve(query: str) -> list[PolicyChunk]:
        assert "duplicate_charge" in query
        return [PolicyChunk("POL-DUP-1.1", "Duplicate", "Duplicate charge policy")]

    def execute(step, state):
        executed.append(step.tool_or_action)
        return {
            "result_id": "TX-1",
            "tool_name": "get_transactions",
            "data": [
                {
                    "transaction_id": "TX-1",
                    "status": "posted",
                    "amount": 25,
                    "merchant": "Corner Shop",
                        "txn_date": txn_date,
                }
            ],
        }

    try:
        graph = build_graph(retrieve, execute)
        result = graph.invoke(
            {
                "trace_id": "trace-1",
                "customer_id": "C-1",
                "raw_request": "I was charged twice",
                "policy_facts": {
                    "refund_amount": 25,
                    "risk_flag": False,
                    "disputes_last_90_days": 0,
                    "verifier_confidence": 0.9,
                    "verifier_checks_passed": True,
                    "policies_retrieved": 1,
                    "policies_conflict": False,
                    "tool_failed": False,
                },
            }
        )
        assert result["decision"].outcome == "approve"
        assert result["retrieved_chunks"][0]["chunk_id"] == "POL-DUP-1.1"
        assert result["tool_results"][0]["result_id"] == "TX-1"
        assert all(check.passed for check in result["verification"].checks)
        assert executed == ["get_transactions"]
    finally:
        set_fake_client(None)
        get_settings.cache_clear()


@pytest.mark.parametrize(
    ("review", "expected_status", "expected_actions", "expected_amount"),
    [
        ({"action": "approve"}, "approved", ["refund"], 25_000),
        (
            {
                "action": "edit",
                "decision": {
                    "outcome": "approve",
                    "refund_amount": 24_000,
                    "rationale": "Human adjusted the amount",
                    "citations": ["POL-DUP-1.1"],
                    "confidence": 0.9,
                },
            },
            "approved_with_edits",
            ["refund"],
            24_000,
        ),
        ({"action": "reject"}, "rejected", [], 25_000),
    ],
)
def test_graph_pauses_and_resumes_with_review_action(
    monkeypatch, review, expected_status, expected_actions, expected_amount
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    txn_date = (date.today() - timedelta(days=1)).isoformat()
    from app.config import get_settings

    get_settings.cache_clear()
    set_fake_client(
        FakeLLM(
            [
                '{"customer_id":"C-1","dispute_type":"duplicate_charge",'
                f'"merchant":"Corner Shop","amount":25000,"txn_date":"{txn_date}",'
                '"description":"Duplicate charge","urgency":"normal"}',
                '{"steps":[]}',
                '{"outcome":"approve","refund_amount":25000,"rationale":"Duplicate charge",'
                '"citations":["POL-DUP-1.1"],"confidence":0.9}',
            ]
        )
    )
    config = {"configurable": {"thread_id": f"case-25k-{review['action']}"}}
    actions: list[str] = []

    try:
        graph = build_graph(
            lambda _: [PolicyChunk("POL-DUP-1.1", "Duplicate", "Policy")],
            lambda step, state: None,
            checkpointer=MemorySaver(),
            act_executor=lambda state: actions.append("refund") or [{"refund_id": "R-1"}],
        )
        state = {
            "trace_id": "trace-2",
            "customer_id": "C-1",
            "raw_request": "I was charged twice for 25000",
            "policy_facts": {
                "refund_amount": 25_000,
                "risk_flag": False,
                "disputes_last_90_days": 0,
                "verifier_confidence": 0.9,
                "verifier_checks_passed": True,
                "policies_retrieved": 1,
                "policies_conflict": False,
                "tool_failed": False,
            },
        }
        paused = graph.invoke(state, config)
        assert paused["approval_status"] == "pending"
        assert actions == []

        resumed = graph.invoke(Command(resume=review), config)

        assert resumed["approval_status"] == expected_status
        assert resumed["decision"].refund_amount == expected_amount
        expected_results = [{"refund_id": "R-1"}] if expected_actions else []
        assert resumed.get("actions_taken", []) == expected_results
        assert actions == expected_actions
    finally:
        set_fake_client(None)
        get_settings.cache_clear()


def test_graph_escalates_when_fallback_output_remains_invalid(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "backup-model")
    from app.config import get_settings

    get_settings.cache_clear()
    client = FakeLLM(["invalid", "still invalid", "also invalid"])
    set_fake_client(client)
    try:
        graph = build_graph(lambda _: [], lambda step, state: None)
        result = graph.invoke(
            {"trace_id": "trace-fail", "customer_id": "C-2", "raw_request": "Help"}
        )

        assert result["status"] == "escalated"
        assert result["escalation_node"] == "intake"
        assert "escalate to human" in result["escalation_message"]
        assert len(client.calls) == 3
    finally:
        set_fake_client(None)
        get_settings.cache_clear()
