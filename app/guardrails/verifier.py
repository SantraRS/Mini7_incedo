"""Deterministic checks that ground a proposed decision in retrieved evidence."""

from __future__ import annotations

import re
from datetime import date
from math import isclose
from typing import Any

from app.schemas import Decision, DisputeRequest, VerificationCheck, VerificationReport

DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _transactions(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for result in tool_results:
        data = result.get("data")
        if isinstance(data, list):
            rows.extend(row for row in data if isinstance(row, dict))
        elif isinstance(data, dict) and "transaction_id" in data:
            rows.append(data)
    return rows


def _check(name: str, passed: bool, details: str) -> VerificationCheck:
    return VerificationCheck(name=name, passed=passed, details=details)


def _matches_transaction_amount(value: object, amount: float) -> bool:
    try:
        return isclose(float(value), amount, abs_tol=0.005)
    except (TypeError, ValueError):
        return False


def verify_decision(
    decision: Decision,
    request: DisputeRequest,
    retrieved_chunks: list[dict[str, Any]],
    tool_results: list[dict[str, Any]],
    *,
    approval_required: bool = False,
    actions_taken: list[dict[str, Any]] | None = None,
) -> VerificationReport:
    """Check citations, refund amount, mentioned facts, gate consistency, and schema."""
    valid_citations = {
        str(chunk["chunk_id"])
        for chunk in retrieved_chunks
        if chunk.get("chunk_id") is not None
    }
    valid_citations.update(
        str(result["result_id"])
        for result in tool_results
        if result.get("result_id") is not None
    )
    citations_pass = bool(decision.citations) and all(
        citation in valid_citations for citation in decision.citations
    )
    citations_details = (
        "All citation IDs exist in the retrieved evidence"
        if citations_pass
        else "At least one citation is missing or not in the retrieved evidence"
    )

    transaction_rows = _transactions(tool_results)
    amount_pass = decision.outcome != "approve" or any(
        row.get("status") == "posted"
        and _matches_transaction_amount(row.get("amount"), decision.refund_amount)
        for row in transaction_rows
    )

    rationale_dates = DATE_PATTERN.findall(decision.rationale)
    known_dates = {
        str(value)[:10]
        for row in transaction_rows
        for value in (row.get("txn_date"), row.get("posted_at"))
        if value
    }
    dates_pass = all(date in known_dates for date in rationale_dates)

    known_merchants = {
        str(row["merchant"]).strip().casefold()
        for row in transaction_rows
        if row.get("merchant")
    }
    rationale_text = decision.rationale.casefold()
    if request.merchant:
        expected_merchant = request.merchant.strip().casefold()
        merchant_claimed = "merchant" in rationale_text or expected_merchant in rationale_text
        merchant_pass = not merchant_claimed or (
            expected_merchant in known_merchants and expected_merchant in rationale_text
        )
    elif "merchant" in rationale_text:
        merchant_pass = any(
            merchant in rationale_text for merchant in known_merchants
        )
    else:
        merchant_pass = True

    gate_pass = not (approval_required and bool(actions_taken))
    schema_pass = isinstance(decision, Decision)
    late_report_pass = not request.txn_date or (date.today() - request.txn_date).days <= 30
    checks = [
        _check("citations_exist", citations_pass, citations_details),
        _check(
            "refund_amount_matches_transaction",
            amount_pass,
            "Approved refund amount matches a posted transaction"
            if amount_pass
            else "Approved refund amount does not match a posted transaction",
        ),
        _check(
            "rationale_dates_match_transactions",
            dates_pass,
            "Every date stated in the rationale appears in transaction evidence"
            if dates_pass
            else "Rationale contains a date absent from transaction evidence",
        ),
        _check(
            "rationale_merchant_matches_transactions",
            merchant_pass,
            "Merchant claim is consistent with transaction evidence"
            if merchant_pass
            else "Merchant claim is absent from or conflicts with transaction evidence",
        ),
        _check(
            "policy_gate_not_bypassed",
            gate_pass,
            "No action bypassed a required human approval"
            if gate_pass
            else "An action occurred despite required human approval",
        ),
        _check(
            "late_reporting_review",
            late_report_pass,
            "Transaction is within the ordinary reporting window"
            if late_report_pass
            else "Late reporting requires human eligibility review",
        ),
        _check("decision_schema_valid", schema_pass, "Decision is a validated Pydantic model"),
    ]
    confidence = sum(check.passed for check in checks) / len(checks)
    return VerificationReport(checks=checks, overall_confidence=confidence)
