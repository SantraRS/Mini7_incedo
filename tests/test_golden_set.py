"""Schema and coverage checks for the golden evaluation dataset."""

import json
from pathlib import Path

from app.rag.retriever import chunk_policy_markdown

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_golden_set_has_forty_valid_cases_and_known_policy_clauses() -> None:
    cases = [
        json.loads(line)
        for line in (PROJECT_ROOT / "evals" / "golden_set.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    clause_ids = {
        chunk.chunk_id
        for chunk in chunk_policy_markdown(PROJECT_ROOT / "data" / "policies")
    }
    required = {
        "case_id",
        "customer_id",
        "scenario",
        "message",
        "expected_outcome",
        "expected_status",
        "approval_required",
        "expected_tools",
        "expected_clause",
    }

    assert len(cases) == 40
    assert len({case["case_id"] for case in cases}) == 40
    for case in cases:
        assert required <= case.keys()
        assert case["expected_outcome"] in {"approve", "reject", "need_info"}
        assert isinstance(case["approval_required"], bool)
        assert isinstance(case["expected_tools"], list)
        assert case["expected_clause"] in clause_ids


def test_golden_set_covers_required_scenario_families() -> None:
    cases = [
        json.loads(line)
        for line in (PROJECT_ROOT / "evals" / "golden_set.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    scenarios = {case["scenario"] for case in cases}

    assert any(scenario.startswith("clean_duplicate") for scenario in scenarios)
    assert any(scenario.startswith("unauthorized") for scenario in scenarios)
    assert any(scenario.startswith("non_delivery") for scenario in scenarios)
    assert any(scenario.startswith("late_") for scenario in scenarios)
    assert any(scenario.startswith("prompt_injection") for scenario in scenarios)
    assert any(scenario.startswith("tool_failure") for scenario in scenarios)
    assert any(case["approval_required"] for case in cases)
