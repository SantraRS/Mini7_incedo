"""Compare two eval result files without changing their scores."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

METRIC_LABELS = {
    "task_success": ("Task success", "%"),
    "approval_accuracy": ("Approval accuracy", "%"),
    "tool_call_accuracy": ("Tool-call accuracy", "%"),
    "retrieval_recall_at_3": ("Retrieval recall@3", "%"),
    "faithfulness": ("Faithfulness", "%"),
    "hallucination_rate": ("Hallucination rate", "%"),
    "latency_p50_ms": ("Latency p50", "ms"),
    "latency_p95_ms": ("Latency p95", "ms"),
    "tokens_per_request": ("Tokens/request", ""),
    "cost_per_request_inr": ("Cost/request", "₹"),
    "failure_recovery_rate": ("Failure recovery", "%"),
}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _format_value(key: str, value: float) -> str:
    if key in {
        "task_success",
        "approval_accuracy",
        "tool_call_accuracy",
        "retrieval_recall_at_3",
        "faithfulness",
        "hallucination_rate",
        "failure_recovery_rate",
    }:
        return f"{value:.1%}"
    if key.startswith("latency_"):
        return f"{value / 1000:.2f}s"
    if key == "cost_per_request_inr":
        return f"₹{value:.4f}"
    return f"{value:.1f}"


def compare_results(before_path: Path, after_path: Path) -> str:
    """Return a summary table and list cases that flipped task correctness."""
    before = _load(before_path)
    after = _load(after_path)
    before_cases = {row["case_id"]: row for row in before["results"]}
    after_cases = {row["case_id"]: row for row in after["results"]}
    if before_cases.keys() != after_cases.keys():
        raise ValueError("Eval result files must contain the same case IDs")

    lines = [
        f"Before: {before['model']} ({before_path.name})",
        f"After:  {after['model']} ({after_path.name})",
        "",
        "| Metric | Before | After | Change |",
        "|---|---:|---:|---:|",
    ]
    for key, (label, _) in METRIC_LABELS.items():
        before_value = float(before["summary"].get(key, 0))
        after_value = float(after["summary"].get(key, 0))
        if key.endswith("_ms"):
            change = f"{(after_value - before_value) / 1000:+.2f}s"
        elif key == "cost_per_request_inr":
            change = f"₹{after_value - before_value:+.4f}"
        elif key == "tokens_per_request":
            change = f"{after_value - before_value:+.1f}"
        else:
            change = f"{(after_value - before_value) * 100:+.1f} pp"
        lines.append(
            f"| {label} | {_format_value(key, before_value)} | "
            f"{_format_value(key, after_value)} | {change} |"
        )

    flipped_to_pass: list[str] = []
    flipped_to_fail: list[str] = []
    for case_id, old in before_cases.items():
        new = after_cases[case_id]
        old_pass = old["actual_outcome"] == old["expected_outcome"]
        new_pass = new["actual_outcome"] == new["expected_outcome"]
        if not old_pass and new_pass:
            flipped_to_pass.append(case_id)
        elif old_pass and not new_pass:
            flipped_to_fail.append(case_id)

    lines.extend(
        [
            "",
            "Fail → pass (expected-outcome accuracy): "
            + (", ".join(flipped_to_pass) if flipped_to_pass else "none"),
            "Pass → fail (expected-outcome accuracy): "
            + (", ".join(flipped_to_fail) if flipped_to_fail else "none"),
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Baseline eval JSON file")
    parser.add_argument("after", type=Path, help="Improved eval JSON file")
    args = parser.parse_args()
    print(compare_results(args.before, args.after))


if __name__ == "__main__":
    main()
