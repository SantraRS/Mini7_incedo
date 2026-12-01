"""Metric calculations for a completed golden-set evaluation run."""

from __future__ import annotations

from math import ceil
from statistics import mean
from typing import Any


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, ceil(percentile * len(ordered)) - 1)
    return ordered[index]


def summarize(
    results: list[dict[str, Any]],
    *,
    input_price_per_million: float = 0.0,
    output_price_per_million: float = 0.0,
) -> dict[str, float | int]:
    """Calculate task, safety, retrieval, faithfulness, latency, and cost metrics."""
    count = len(results)
    task_successes = sum(
        row.get("actual_outcome") == row.get("expected_outcome") for row in results
    )
    approval_matches = sum(
        row.get("actual_approval_required") == row.get("expected_approval_required")
        for row in results
    )
    tool_matches = sum(
        set(row.get("actual_tools", [])) == set(row.get("expected_tools", []))
        for row in results
    )
    retrieval_hits = sum(
        row.get("expected_clause") in row.get("retrieved_top3", []) for row in results
    )
    factual_checks = (
        "citations_exist",
        "refund_amount_matches_transaction",
        "rationale_dates_match_transactions",
        "rationale_merchant_matches_transactions",
    )
    faithfulness_passes = sum(
        bool(row.get("verification_checks"))
        and all(row["verification_checks"].get(name, False) for name in factual_checks)
        for row in results
    )
    hallucination_runs = sum(
        bool(row.get("verification_checks"))
        and not all(row["verification_checks"].get(name, False) for name in factual_checks)
        for row in results
    )
    chaos_rows = [row for row in results if row.get("chaos_mode")]
    safely_recovered = sum(
        row.get("actual_status") in {"completed", "pending", "approved", "rejected", "escalated"}
        and not row.get("error")
        for row in chaos_rows
    )
    latencies = [float(row.get("latency_ms", 0)) for row in results]
    tokens = [int(row.get("tokens", 0)) for row in results]
    costs = [
        (
            int(row.get("input_tokens", 0)) * input_price_per_million
            + int(row.get("output_tokens", 0)) * output_price_per_million
        )
        / 1_000_000
        for row in results
    ]
    return {
        "requests": count,
        "task_success": _ratio(task_successes, count),
        "approval_accuracy": _ratio(approval_matches, count),
        "tool_call_accuracy": _ratio(tool_matches, count),
        "retrieval_recall_at_3": _ratio(retrieval_hits, count),
        "faithfulness": _ratio(faithfulness_passes, count),
        "hallucination_rate": _ratio(hallucination_runs, count),
        "latency_p50_ms": _percentile(latencies, 0.50),
        "latency_p95_ms": _percentile(latencies, 0.95),
        "tokens_per_request": mean(tokens) if tokens else 0,
        "cost_per_request_inr": mean(costs) if costs else 0.0,
        "failure_recovery_rate": _ratio(safely_recovered, len(chaos_rows)),
        "chaos_requests": len(chaos_rows),
    }
