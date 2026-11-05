"""Tests for the deterministic mock-bank seed dataset."""

from mock_bank_api.seed import build_seed_data


def test_seed_data_has_required_counts_and_planted_cases() -> None:
    data = build_seed_data()
    assert len(data["customers"]) == 30
    assert len(data["transactions"]) == 500
    assert data["disputes"]
    assert {item["customer_id"] for item in data["customers"] if item["risk_flag"]} == {
        "CUST-019",
        "CUST-027",
    }
    assert sum(bool(item.get("planted_duplicate")) for item in data["transactions"]) == 6
    repeat_disputes = [item for item in data["disputes"] if item["customer_id"] == "CUST-007"]
    assert len(repeat_disputes) == 3


def test_seed_generation_is_deterministic() -> None:
    assert build_seed_data() == build_seed_data()
