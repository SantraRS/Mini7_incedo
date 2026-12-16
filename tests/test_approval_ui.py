"""Tests for dispute intake from the Streamlit user interface."""

import pytest

from ui import approval_app


def test_submit_dispute_trims_fields_and_calls_api(monkeypatch) -> None:
    calls: list[tuple[str, dict[str, str]]] = []

    def fake_api_post(path: str, body: dict[str, str]) -> dict[str, str]:
        calls.append((path, body))
        return {"dispute_id": "case-1", "status": "pending"}

    monkeypatch.setattr(approval_app, "api_post", fake_api_post)

    result = approval_app.submit_dispute(" CUST-001 ", "  Charged twice.  ")

    assert result == {"dispute_id": "case-1", "status": "pending"}
    assert calls == [
        (
            "/disputes",
            {"customer_id": "CUST-001", "message": "Charged twice."},
        )
    ]


@pytest.mark.parametrize(
    ("customer_id", "message", "expected_error"),
    [
        ("  ", "Charged twice", "Enter a customer ID."),
        ("CUST-001", " \n ", "Describe the disputed transaction."),
    ],
)
def test_submit_dispute_rejects_blank_fields(
    customer_id: str,
    message: str,
    expected_error: str,
) -> None:
    with pytest.raises(ValueError, match=expected_error):
        approval_app.submit_dispute(customer_id, message)
