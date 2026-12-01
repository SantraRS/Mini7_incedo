"""Deterministic grounding checks for proposed decisions."""

from datetime import date, timedelta

from app.agent.nodes.verify import verify_node
from app.guardrails.verifier import verify_decision
from app.llm.adapter import FakeLLM, set_fake_client
from app.schemas import Decision, DisputeRequest, VerificationReport


def case() -> tuple[Decision, DisputeRequest, list[dict[str, object]], list[dict[str, object]]]:
    decision = Decision(
        outcome="approve",
        refund_amount=849,
        rationale=(
            "Duplicate charge at merchant Banyan Cafe on "
            f"{(date.today() - timedelta(days=1)).isoformat()}."
        ),
        citations=["POL-DUP-1.1", "bank-TX-1"],
        confidence=0.9,
    )
    request = DisputeRequest(
        customer_id="C-1",
        dispute_type="duplicate_charge",
        merchant="Banyan Cafe",
        amount=849,
        txn_date=date.today() - timedelta(days=1),
        description="I was charged twice.",
    )
    chunks = [{"chunk_id": "POL-DUP-1.1", "title": "Duplicate", "text": "policy"}]
    tools = [
        {
            "result_id": "bank-TX-1",
            "tool_name": "get_transactions",
            "data": [
                {
                    "transaction_id": "TX-1",
                    "status": "posted",
                    "amount": 849,
                    "merchant": "Banyan Cafe",
                    "txn_date": (date.today() - timedelta(days=1)).isoformat(),
                }
            ],
        }
    ]
    return decision, request, chunks, tools


def test_grounded_decision_passes_all_deterministic_checks() -> None:
    decision, request, chunks, tools = case()

    report = verify_decision(decision, request, chunks, tools)

    assert report.checks
    assert all(check.passed for check in report.checks)
    assert report.overall_confidence == 1.0


def test_verifier_catches_fake_citation_wrong_amount_date_and_merchant() -> None:
    decision, request, chunks, tools = case()
    bad_decision = decision.model_copy(
        update={
            "refund_amount": 1_000,
            "rationale": "Merchant Wrong Seller charged on 2026-11-08.",
            "citations": ["POL-FAKE-9.9"],
        }
    )

    report = verify_decision(bad_decision, request, chunks, tools)
    results = {check.name: check.passed for check in report.checks}

    assert results["citations_exist"] is False
    assert results["refund_amount_matches_transaction"] is False
    assert results["rationale_dates_match_transactions"] is False
    assert results["rationale_merchant_matches_transactions"] is False
    assert report.overall_confidence < 1.0


def test_verifier_flags_actions_that_bypass_required_approval() -> None:
    decision, request, chunks, tools = case()

    report = verify_decision(
        decision,
        request,
        chunks,
        tools,
        approval_required=True,
        actions_taken=[{"refund_id": "R-1"}],
    )

    gate_check = next(check for check in report.checks if check.name == "policy_gate_not_bypassed")
    assert gate_check.passed is False


def test_late_reporting_requires_human_eligibility_review() -> None:
    decision, request, chunks, tools = case()
    late_request = request.model_copy(update={"txn_date": date(2026, 9, 1)})

    report = verify_decision(decision, late_request, chunks, tools)

    late_check = next(check for check in report.checks if check.name == "late_reporting_review")
    assert late_check.passed is False
    assert report.overall_confidence < 1.0


def test_optional_groundedness_signal_is_pydantic_and_non_blocking(monkeypatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_GROUNDEDNESS_ENABLED", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    decision, request, chunks, tools = case()
    client = FakeLLM(['{"grounded":true,"concerns":[]}'])
    set_fake_client(client)
    try:
        result = verify_node(
            {
                "trace_id": "grounded-1",
                "decision": decision,
                "request": request,
                "retrieved_chunks": chunks,
                "tool_results": tools,
            }
        )
        report = result["verification"]
        assert isinstance(report, VerificationReport)
        assert report.groundedness is not None
        assert report.groundedness.grounded is True
        assert len(client.calls) == 1
    finally:
        set_fake_client(None)
        get_settings.cache_clear()
