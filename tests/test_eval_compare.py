"""Comparison script coverage for real-model eval artifacts."""

import json

import pytest

from evals.compare import compare_results


def _result_file(path, model: str, outcomes: list[str]) -> None:
    cases = [
        {
            "case_id": case_id,
            "expected_outcome": expected,
            "actual_outcome": actual,
        }
        for case_id, expected, actual in (
            ("case-1", "approve", outcomes[0]),
            ("case-2", "need_info", outcomes[1]),
        )
    ]
    summary = {
        "task_success": sum(row["expected_outcome"] == row["actual_outcome"] for row in cases)
        / len(cases),
        "approval_accuracy": 0.5,
        "tool_call_accuracy": 0.5,
        "retrieval_recall_at_3": 0.5,
        "faithfulness": 0.5,
        "hallucination_rate": 0.5,
        "latency_p50_ms": 1_000,
        "latency_p95_ms": 2_000,
        "tokens_per_request": 100,
        "cost_per_request_inr": 0,
        "failure_recovery_rate": 1,
    }
    path.write_text(
        json.dumps({"model": model, "summary": summary, "results": cases}),
        encoding="utf-8",
    )


def test_compare_reports_metric_table_and_case_flips(tmp_path) -> None:
    before_path = tmp_path / "before.json"
    after_path = tmp_path / "after.json"
    _result_file(before_path, "qwen2.5:3b-instruct", ["need_info", "need_info"])
    _result_file(after_path, "qwen2.5:3b-instruct", ["approve", "reject"])

    report = compare_results(before_path, after_path)

    assert "| Task success | 50.0% | 50.0% | +0.0 pp |" in report
    assert "Fail → pass (expected-outcome accuracy): case-1" in report
    assert "Pass → fail (expected-outcome accuracy): case-2" in report


def test_compare_requires_matching_case_ids(tmp_path) -> None:
    before_path = tmp_path / "before.json"
    after_path = tmp_path / "after.json"
    _result_file(before_path, "local", ["approve", "need_info"])
    _result_file(after_path, "local", ["approve", "need_info"])
    after_data = json.loads(after_path.read_text(encoding="utf-8"))
    after_data["results"][0]["case_id"] = "different-case"
    after_path.write_text(json.dumps(after_data), encoding="utf-8")

    with pytest.raises(ValueError, match="same case IDs"):
        compare_results(before_path, after_path)
