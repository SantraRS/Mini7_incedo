"""Pure Python approval gate for proposed dispute actions."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PolicyContext:
    """Facts collected before deciding whether a human must review a case."""

    refund_amount: float
    risk_flag: bool
    disputes_last_90_days: int
    verifier_confidence: float
    verifier_checks_passed: bool
    policies_retrieved: int
    policies_conflict: bool
    tool_failed: bool
    fee_adjustment: bool = False
    prior_courtesy_adjustment: bool = False


@dataclass(frozen=True)
class ApprovalRequirement:
    """Deterministic approval-gate result and the rules that triggered it."""

    required: bool
    reasons: tuple[str, ...]


def approval_requirement(context: PolicyContext) -> ApprovalRequirement:
    """Return whether approval is required, using only deterministic case facts."""
    if context.refund_amount < 0:
        raise ValueError("Refund amount cannot be negative")
    if context.disputes_last_90_days < 0:
        raise ValueError("Dispute count cannot be negative")
    if not 0 <= context.verifier_confidence <= 1:
        raise ValueError("Verifier confidence must be between 0 and 1")
    if context.policies_retrieved < 0:
        raise ValueError("Retrieved policy count cannot be negative")

    reasons: list[str] = []
    if context.refund_amount > 10_000:
        reasons.append("refund exceeds ₹10,000")
    if context.risk_flag:
        reasons.append("customer risk flag is set")
    if context.disputes_last_90_days > 2:
        reasons.append("more than two disputes in the last 90 days")
    if context.verifier_confidence < 0.7:
        reasons.append("verifier confidence is below 0.7")
    if not context.verifier_checks_passed:
        reasons.append("one or more verifier checks failed")
    if context.policies_conflict:
        reasons.append("retrieved policies conflict")
    if context.policies_retrieved == 0:
        reasons.append("no policy was retrieved")
    if context.tool_failed:
        reasons.append("a tool failed after retries")
    if context.fee_adjustment and (
        context.refund_amount > 1_000 or context.prior_courtesy_adjustment
    ):
        reasons.append("fee courtesy authority requires human approval")
    return ApprovalRequirement(required=bool(reasons), reasons=tuple(reasons))
