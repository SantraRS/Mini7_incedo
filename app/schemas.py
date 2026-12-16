"""Typed inputs and outputs shared by the dispute agent."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class DisputeRequest(BaseModel):
    """A normalized customer dispute request."""

    customer_id: str
    dispute_type: Literal[
        "duplicate_charge", "unauthorized", "non_delivery", "fee_reversal", "other"
    ]
    merchant: str | None = None
    amount: float | None = Field(default=None, ge=0)
    txn_date: date | None = None
    description: str
    urgency: Literal["low", "normal", "high"] = "normal"


class PlanStep(BaseModel):
    """One ordered action proposed by the planner."""

    tool_or_action: Literal["get_customer", "get_transactions", "get_disputes"]
    reason: str


class Plan(BaseModel):
    """Ordered plan for gathering evidence and resolving a dispute."""

    steps: list[PlanStep]


class Decision(BaseModel):
    """A proposed outcome grounded in retrieved policy or tool evidence."""

    outcome: Literal["approve", "reject", "need_info"]
    refund_amount: float = Field(default=0, ge=0)
    rationale: str
    citations: list[str]
    confidence: float = Field(ge=0, le=1)


class HumanReview(BaseModel):
    """Human decision used to resume an interrupted dispute run."""

    action: Literal["approve", "edit", "reject"]
    decision: Decision | None = None


class VerificationCheck(BaseModel):
    """One named deterministic verifier result."""

    name: str
    passed: bool
    details: str


class GroundednessAssessment(BaseModel):
    """Soft LLM signal about whether rationale is supported by evidence."""

    grounded: bool
    concerns: list[str]


class VerificationReport(BaseModel):
    """Deterministic decision checks and their later-computed confidence."""

    checks: list[VerificationCheck]
    overall_confidence: float = Field(default=0, ge=0, le=1)
    groundedness: GroundednessAssessment | None = None
