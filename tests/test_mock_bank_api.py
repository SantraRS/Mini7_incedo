"""Offline tests for mock API idempotency and chaos responses."""

from fastapi.testclient import TestClient

from mock_bank_api import main as bank_api


def test_refund_endpoint_is_idempotent() -> None:
    bank_api.refunds.clear()
    bank_api.idempotent_results.clear()
    client = TestClient(bank_api.app)
    payload = {
        "customer_id": "CUST-001",
        "transaction_id": "TXN-001-001",
        "amount": 849.0,
        "currency": "INR",
        "reason": "confirmed duplicate debit",
    }
    headers = {"Idempotency-Key": "case-1-refund"}

    first = client.post("/refunds", json=payload, headers=headers)
    second = client.post("/refunds", json=payload, headers=headers)

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert len(bank_api.refunds) == 1


def test_side_effect_requires_idempotency_key() -> None:
    client = TestClient(bank_api.app)
    response = client.post(
        "/tickets",
        json={"customer_id": "CUST-001", "subject": "Review", "description": "Please review"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Idempotency-Key header is required"


def test_chaos_header_injects_gateway_timeout_and_server_error() -> None:
    client = TestClient(bank_api.app)

    timed_out = client.get("/health", headers={"X-Chaos-Mode": "timeout"})
    failed = client.get("/health", headers={"X-Chaos-Mode": "error"})

    assert timed_out.status_code == 504
    assert failed.status_code == 500


def test_customer_transaction_and_dispute_read_endpoints() -> None:
    client = TestClient(bank_api.app)

    customer = client.get("/customers/CUST-001")
    transactions = client.get("/customers/CUST-001/transactions?from=2026-11-01&to=2026-11-30")
    disputes = client.get("/customers/CUST-007/disputes")

    assert customer.status_code == 200
    assert customer.json()["kyc_status"] == "verified"
    assert transactions.status_code == 200
    assert len(transactions.json()) == 2
    assert disputes.status_code == 200
    assert len(disputes.json()) == 4


def test_ticket_and_email_writes_require_and_reuse_idempotency_key() -> None:
    bank_api.tickets.clear()
    bank_api.emails.clear()
    bank_api.idempotent_results.clear()
    client = TestClient(bank_api.app)
    headers = {"Idempotency-Key": "case-2-notice"}
    ticket_payload = {
        "customer_id": "CUST-001",
        "subject": "Dispute review",
        "description": "Review the disputed transaction",
    }
    email_payload = {
        "customer_id": "CUST-001",
        "recipient": "customer@example.test",
        "subject": "Dispute received",
        "body": "We received your dispute.",
    }

    ticket_one = client.post("/tickets", json=ticket_payload, headers=headers)
    ticket_two = client.post("/tickets", json=ticket_payload, headers=headers)
    email_one = client.post("/emails", json=email_payload, headers=headers)
    email_two = client.post("/emails", json=email_payload, headers=headers)

    assert ticket_one.json() == ticket_two.json()
    assert email_one.json() == email_two.json()
    assert len(bank_api.tickets) == len(bank_api.emails) == 1


def test_slow_chaos_mode_returns_success(monkeypatch) -> None:
    monkeypatch.setenv("CHAOS_SLOW_SECONDS", "0.001")
    response = TestClient(bank_api.app).get("/health", headers={"X-Chaos-Mode": "slow"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_compose_healthcheck_can_disable_environment_chaos(monkeypatch) -> None:
    monkeypatch.setenv("CHAOS_MODE", "error")
    response = TestClient(bank_api.app).get("/health", headers={"X-Chaos-Mode": "off"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
