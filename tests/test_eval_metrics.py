"""Metric math and an offline limited golden-set run."""

import json

from evals.metrics import summarize
from evals.run_evals import _result_model_name, run_evaluation


def test_result_model_name_records_configured_local_model() -> None:
    assert _result_model_name(False, "qwen2.5:3b-instruct") == "qwen2.5:3b-instruct"
    assert _result_model_name(True, "qwen2.5:3b-instruct") == "fake-llm-fixture"


def test_metrics_compute_accuracy_percentiles_and_chaos_recovery() -> None:
    rows = [
        {
            "expected_outcome": "approve",
            "actual_outcome": "approve",
            "expected_approval_required": False,
            "actual_approval_required": False,
            "expected_tools": ["get_transactions"],
            "actual_tools": ["get_transactions"],
            "expected_clause": "POL-DUP-2.1",
            "retrieved_top3": ["POL-DUP-2.1"],
            "verification_checks": {
                "citations_exist": True,
                "refund_amount_matches_transaction": True,
                "rationale_dates_match_transactions": True,
                "rationale_merchant_matches_transactions": True,
            },
            "latency_ms": 10,
            "tokens": 100,
            "input_tokens": 80,
            "output_tokens": 20,
        },
        {
            "expected_outcome": "need_info",
            "actual_outcome": "need_info",
            "expected_approval_required": True,
            "actual_approval_required": True,
            "expected_tools": ["get_customer"],
            "actual_tools": ["get_customer"],
            "expected_clause": "POL-LIMIT-2.3",
            "retrieved_top3": [],
            "verification_checks": {
                "citations_exist": False,
                "refund_amount_matches_transaction": True,
                "rationale_dates_match_transactions": True,
                "rationale_merchant_matches_transactions": True,
            },
            "latency_ms": 30,
            "tokens": 200,
            "input_tokens": 160,
            "output_tokens": 40,
            "chaos_mode": "timeout",
            "actual_status": "pending",
            "error": None,
        },
    ]

    summary = summarize(
        rows, input_price_per_million=1_000_000, output_price_per_million=1_000_000
    )

    assert summary["task_success"] == 1
    assert summary["approval_accuracy"] == 1
    assert summary["retrieval_recall_at_3"] == 0.5
    assert summary["faithfulness"] == 0.5
    assert summary["hallucination_rate"] == 0.5
    assert summary["latency_p50_ms"] == 10
    assert summary["latency_p95_ms"] == 30
    assert summary["failure_recovery_rate"] == 1
    assert summary["cost_per_request_inr"] == 150


def test_fake_evaluation_limit_writes_json_result(tmp_path) -> None:
    output = tmp_path / "eval.json"

    payload = run_evaluation(
        model="local",
        limit=2,
        fake_llm=True,
        output_path=output,
    )

    written = json.loads(output.read_text(encoding="utf-8"))
    assert payload["model"] == "fake-llm-fixture"
    assert payload["provider"] == "fake"
    assert payload["run_mode"] == "fake"
    assert payload["summary"]["requests"] == 2
    assert len(written["results"]) == 2
