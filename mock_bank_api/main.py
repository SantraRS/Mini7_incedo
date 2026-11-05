"""Mock bank API with deterministic data, idempotent writes, and chaos injection."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.responses import Response

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "seed"
DATA_DIR = Path(os.environ.get("MOCK_DATA_DIR", DEFAULT_DATA_DIR))


def _read_table(name: str) -> list[dict[str, Any]]:
    path = DATA_DIR / f"{name}.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


customers = {item["customer_id"]: item for item in _read_table("customers")}
transactions = _read_table("transactions")
disputes = _read_table("disputes")
refunds: list[dict[str, Any]] = []
tickets: list[dict[str, Any]] = []
emails: list[dict[str, Any]] = []
idempotent_results: dict[tuple[str, str], dict[str, Any]] = {}

app = FastAPI(title="Mock Bank API", version="0.1.0")


class RefundRequest(BaseModel):
    customer_id: str
    transaction_id: str
    amount: float = Field(gt=0)
    currency: str = "INR"
    reason: str


class TicketRequest(BaseModel):
    customer_id: str
    subject: str
    description: str


class EmailRequest(BaseModel):
    customer_id: str
    recipient: str
    subject: str
    body: str


@app.middleware("http")
async def chaos_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Inject a timeout response, a server error, or latency via env/header."""
    mode = request.headers.get("X-Chaos-Mode", os.environ.get("CHAOS_MODE", "off"))
    mode = mode.lower()
    if mode in {"timeout", "504"}:
        return JSONResponse(status_code=504, content={"detail": "Injected upstream timeout"})
    if mode in {"error", "500"}:
        return JSONResponse(status_code=500, content={"detail": "Injected mock bank failure"})
    if mode == "slow":
        delay = float(os.environ.get("CHAOS_SLOW_SECONDS", "2"))
        await asyncio.sleep(max(0.0, min(delay, 30.0)))
    return await call_next(request)


def _require_customer(customer_id: str) -> dict[str, Any]:
    customer = customers.get(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


def _create_idempotent(
    endpoint: str,
    idempotency_key: str | None,
    body: BaseModel,
    records: list[dict[str, Any]],
    prefix: str,
) -> dict[str, Any]:
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")
    key = (endpoint, idempotency_key.strip())
    if key in idempotent_results:
        return idempotent_results[key]
    record = {
        f"{prefix}_id": f"{prefix.upper()}-{uuid4().hex[:12]}",
        **body.model_dump(),
        "status": "created",
    }
    records.append(record)
    idempotent_results[key] = record
    return record


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/customers/{customer_id}")
async def get_customer(customer_id: str) -> dict[str, Any]:
    return _require_customer(customer_id)


@app.get("/customers/{customer_id}/transactions")
async def get_transactions(
    customer_id: str,
    from_date: Annotated[date | None, Query(alias="from")] = None,
    to_date: Annotated[date | None, Query(alias="to")] = None,
) -> list[dict[str, Any]]:
    _require_customer(customer_id)
    rows = [item for item in transactions if item["customer_id"] == customer_id]
    if from_date is not None:
        rows = [item for item in rows if date.fromisoformat(item["txn_date"]) >= from_date]
    if to_date is not None:
        rows = [item for item in rows if date.fromisoformat(item["txn_date"]) <= to_date]
    return rows


@app.get("/customers/{customer_id}/disputes")
async def get_disputes(customer_id: str) -> list[dict[str, Any]]:
    _require_customer(customer_id)
    return [item for item in disputes if item["customer_id"] == customer_id]


@app.post("/refunds", status_code=201)
async def create_refund(
    body: RefundRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _require_customer(body.customer_id)
    transaction = next(
        (
            item
            for item in transactions
            if item["transaction_id"] == body.transaction_id
            and item["customer_id"] == body.customer_id
        ),
        None,
    )
    if transaction is None or transaction["status"] != "posted":
        raise HTTPException(status_code=404, detail="Posted transaction not found for customer")
    if body.currency != transaction["currency"] or body.amount > transaction["amount"]:
        raise HTTPException(
            status_code=422,
            detail="Refund currency or amount exceeds the posted transaction",
        )
    return _create_idempotent("refunds", idempotency_key, body, refunds, "refund")


@app.post("/tickets", status_code=201)
async def create_ticket(
    body: TicketRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _require_customer(body.customer_id)
    return _create_idempotent("tickets", idempotency_key, body, tickets, "ticket")


@app.post("/emails", status_code=201)
async def create_email(
    body: EmailRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _require_customer(body.customer_id)
    return _create_idempotent("emails", idempotency_key, body, emails, "email")
