"""Every deterministic human-approval rule and its boundary conditions."""

import pytest

from app.agent.nodes.policy_gate import policy_gate_node
from app.guardrails.policy_rules import PolicyContext, approval_requirement
from app.schemas import Decision, VerificationCheck, VerificationReport


def context(**overrides: object) -> PolicyContext:
    values: dict[str, object] = {
        "refund_amount": 1_000,
        "risk_flag": False,
        "disputes_last_90_days": 0,
        "verifier_confidence": 0.9,
        "verifier_checks_passed": True,
        "policies_retrieved": 2,
        "policies_conflict": False,
        "tool_failed": False,
    }
    values.update(overrides)
    return PolicyContext(**values)  # type: ignore[arg-type]


def test_clean_low_value_case_does_not_require_approval() -> None:
    result = approval_requirement(context())

    assert result.required is False
    assert result.reasons == ()


@pytest.mark.parametrize(
    ("overrides", "expected_reason"),
    [
        ({"refund_amount": 10_000.01}, "refund exceeds ₹10,000"),
        ({"risk_flag": True}, "customer risk flag is set"),
        (
            {"disputes_last_90_days": 3},
            "more than two disputes in the last 90 days",
        ),
        ({"verifier_confidence": 0.69}, "verifier confidence is below 0.7"),
        ({"verifier_checks_passed": False}, "one or more verifier checks failed"),
        ({"policies_conflict": True}, "retrieved policies conflict"),
        ({"policies_retrieved": 0}, "no policy was retrieved"),
        ({"tool_failed": True}, "a tool failed after retries"),
        (
            {"fee_adjustment": True, "refund_amount": 1_000.01},
            "fee courtesy authority requires human approval",
        ),
        (
            {"fee_adjustment": True, "prior_courtesy_adjustment": True},
            "fee courtesy authority requires human approval",
        ),
    ],
)
def test_each_approval_rule(overrides: dict[str, object], expected_reason: str) -> None:
    result = approval_requirement(context(**overrides))

    assert result.required is True
    assert result.reasons == (expected_reason,)


def test_threshold_boundaries_do_not_trigger_approval() -> None:
    result = approval_requirement(
        context(refund_amount=10_000, disputes_last_90_days=2, verifier_confidence=0.7)
    )

    assert result.required is False


@pytest.mark.parametrize(
    "overrides",
    [
        {"refund_amount": -1},
        {"disputes_last_90_days": -1},
        {"verifier_confidence": 1.1},
        {"policies_retrieved": -1},
    ],
)
def test_invalid_policy_facts_are_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        approval_requirement(context(**overrides))


def test_policy_gate_uses_verifier_confidence_instead_of_llm_confidence() -> None:
    decision = Decision(
        outcome="approve",
        refund_amount=100,
        rationale="Supported",
        citations=["POL-DUP-1.1"],
        confidence=0.99,
    )
    state = {
        "trace_id": "trace-confidence",
        "decision": decision,
        "retrieved_chunks": [{"chunk_id": "POL-DUP-1.1"}],
        "verification": VerificationReport(
            checks=[VerificationCheck(name="grounded", passed=False, details="failed")],
            overall_confidence=0.0,
        ),
        "policy_facts": {
            "refund_amount": 100,
            "risk_flag": False,
            "disputes_last_90_days": 0,
            "verifier_confidence": 0.99,
            "verifier_checks_passed": True,
            "policies_retrieved": 1,
            "policies_conflict": False,
            "tool_failed": False,
        },
    }

    result = policy_gate_node(state)

    assert result["approval_required"] is True
    assert "verifier confidence is below 0.7" in result["approval_reasons"]
    assert "one or more verifier checks failed" in result["approval_reasons"]
