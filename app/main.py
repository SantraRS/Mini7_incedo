"""FastAPI entry point for dispute submissions and human review."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from math import isclose
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from langgraph.types import Command
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.agent.graph import build_graph, postgres_checkpointer
from app.agent.state import AgentState
from app.config import get_settings
from app.rag.ingest import PgVectorStore
from app.rag.retriever import (
    HybridRetriever,
    SentenceTransformerEmbedder,
    chunk_policy_markdown,
)
from app.schemas import HumanReview
from app.tools.registry import build_bank_registry


class DisputeSubmission(BaseModel):
    """Customer ID and natural-language dispute message."""

    customer_id: str = Field(min_length=1)
    message: str = Field(min_length=1)


class DisputeAccepted(BaseModel):
    """Status snapshot returned after a dispute run or review."""

    dispute_id: str
    status: str
    approval_required: bool = False
    approval_reasons: list[str] = Field(default_factory=list)
    decision: dict[str, Any] | None = None
    verification: dict[str, Any] | None = None
    policy_chunks: list[dict[str, Any]] = Field(default_factory=list)
    tool_results: list[dict[str, Any]] = Field(default_factory=list)
    actions_taken: list[dict[str, Any]] = Field(default_factory=list)
    trace_id: str | None = None
    escalation_message: str | None = None


def _thread_config(dispute_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": dispute_id}}


def _snapshot_response(dispute_id: str, values: dict[str, Any]) -> DisputeAccepted:
    decision = values.get("decision")
    if hasattr(decision, "model_dump"):
        decision = decision.model_dump(mode="json")
    verification = values.get("verification")
    if hasattr(verification, "model_dump"):
        verification = verification.model_dump(mode="json")
    status = values.get("status", values.get("approval_status", "processing"))
    return DisputeAccepted(
        dispute_id=dispute_id,
        status=status,
        approval_required=values.get("approval_required", False),
        approval_reasons=values.get("approval_reasons", []),
        decision=decision,
        verification=verification,
        policy_chunks=values.get("retrieved_chunks", []),
        tool_results=values.get("tool_results", []),
        actions_taken=values.get("actions_taken", []),
        trace_id=values.get("trace_id"),
        escalation_message=values.get("escalation_message"),
    )


def create_app(graph: Any = None) -> FastAPI:
    """Create the API, optionally using an injected graph for tests."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if api.state.checkpointer_context is not None:
            api.state.checkpointer_context.__exit__(None, None, None)
        if api.state.pg_store is not None:
            api.state.pg_store.connection.close()
        if api.state.registry is not None:
            with suppress(Exception):
                api.state.registry.http_client.close()

    api = FastAPI(
        title="Bank Dispute Resolution Agent", version="0.1.0", lifespan=lifespan
    )
    api.state.graph = graph
    api.state.checkpointer_context = None
    api.state.pg_store = None
    api.state.registry = None
    graph_init_lock = Lock()

    def get_graph() -> Any:
        if api.state.graph is not None:
            return api.state.graph
        with graph_init_lock:
            if api.state.graph is not None:
                return api.state.graph
            return _initialize_graph()

    def _initialize_graph() -> Any:
        if api.state.graph is not None:
            return api.state.graph
        settings = get_settings()
        store = PgVectorStore(settings.database_url)
        store.ensure_schema()
        api.state.pg_store = store
        policy_dir = Path(__file__).resolve().parents[1] / "data" / "policies"
        chunks = chunk_policy_markdown(policy_dir)
        retriever = HybridRetriever(chunks, SentenceTransformerEmbedder(), store)
        registry = build_bank_registry()
        saver_context = postgres_checkpointer(settings.database_url)
        saver = saver_context.__enter__()
        api.state.checkpointer_context = saver_context
        api.state.registry = registry

        def execute(step, state: AgentState) -> dict[str, Any] | None:
            request = state["request"]
            if step.tool_or_action not in {"get_customer", "get_transactions", "get_disputes"}:
                raise ValueError(f"Planner requested unsupported read tool: {step.tool_or_action}")
            result = registry.invoke(
                step.tool_or_action,
                {"customer_id": request.customer_id},
                execution_node="execute",
            )
            return result.model_dump(mode="json")

        def act(state: AgentState) -> list[dict[str, Any]]:
            request = state["request"]
            decision = state["decision"]
            if decision.outcome == "need_info":
                result = registry.invoke(
                    "create_ticket",
                    {
                        "customer_id": request.customer_id,
                        "subject": f"Dispute follow-up: {request.dispute_type}",
                        "description": decision.rationale,
                    },
                    execution_node="act",
                    idempotency_key=state["idempotency_key"],
                )
                return [result.model_dump(mode="json")]
            if decision.outcome != "approve" or decision.refund_amount <= 0:
                return []
            transactions: list[dict[str, Any]] = []
            for result in state.get("tool_results", []):
                if result.get("tool_name") == "get_transactions":
                    data = result.get("data", [])
                    if isinstance(data, list):
                        transactions.extend(row for row in data if isinstance(row, dict))
            matches = [
                row
                for row in transactions
                if row.get("customer_id") == request.customer_id
                and row.get("status") == "posted"
                and isclose(float(row.get("amount", -1)), decision.refund_amount, abs_tol=0.005)
                and (
                    not request.merchant
                    or str(row.get("merchant", "")).casefold()
                    == request.merchant.casefold()
                )
                and (not request.txn_date or row.get("txn_date") == request.txn_date.isoformat())
            ]
            if not matches:
                raise ValueError("No posted transaction matches the approved refund")
            transaction = sorted(matches, key=lambda row: str(row["transaction_id"]))[-1]
            result = registry.invoke(
                "issue_refund",
                {
                    "customer_id": request.customer_id,
                    "transaction_id": transaction["transaction_id"],
                    "amount": decision.refund_amount,
                    "currency": str(transaction.get("currency", "INR")),
                    "reason": decision.rationale,
                },
                execution_node="act",
                idempotency_key=state["idempotency_key"],
            )
            return [result.model_dump(mode="json")]

        api.state.graph = build_graph(
            retriever.retrieve,
            execute,
            checkpointer=saver,
            act_executor=act,
        )
        return api.state.graph

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.post("/disputes", response_model=DisputeAccepted, status_code=202)
    async def submit_dispute(body: DisputeSubmission) -> DisputeAccepted:
        dispute_id = str(uuid4())
        trace_id = str(uuid4())
        state: AgentState = {
            "trace_id": trace_id,
            "customer_id": body.customer_id,
            "raw_request": body.message,
            # Until the verifier is wired in M3, uncertain cases conservatively pause.
            "policy_facts": {
                "refund_amount": 0,
                "risk_flag": False,
                "disputes_last_90_days": 0,
                "verifier_confidence": 0,
                "verifier_checks_passed": False,
                "policies_retrieved": 0,
                "policies_conflict": False,
                "tool_failed": False,
            },
        }
        graph_instance = await run_in_threadpool(get_graph)
        result = await run_in_threadpool(
            graph_instance.invoke, state, _thread_config(dispute_id)
        )
        return _snapshot_response(dispute_id, result)

    @api.get("/disputes", response_model=list[DisputeAccepted])
    def list_pending_disputes() -> list[DisputeAccepted]:
        graph_instance = get_graph()
        checkpointer = getattr(graph_instance, "checkpointer", None)
        if checkpointer is None or not callable(getattr(checkpointer, "list", None)):
            return []
        pending: dict[str, DisputeAccepted] = {}
        seen: set[str] = set()
        for checkpoint in checkpointer.list(None, limit=2_000):
            configurable = checkpoint.config.get("configurable", {})
            dispute_id = configurable.get("thread_id")
            if not dispute_id or dispute_id in seen:
                continue
            seen.add(dispute_id)
            values = checkpoint.checkpoint.get("channel_values", {})
            if values.get("approval_status") == "pending" or values.get("status") == "escalated":
                pending[dispute_id] = _snapshot_response(dispute_id, values)
        return list(pending.values())

    @api.get("/disputes/{dispute_id}", response_model=DisputeAccepted)
    def get_dispute(dispute_id: str) -> DisputeAccepted:
        snapshot = get_graph().get_state(_thread_config(dispute_id))
        if not snapshot.values:
            raise HTTPException(status_code=404, detail="Dispute not found")
        return _snapshot_response(dispute_id, snapshot.values)

    @api.post("/disputes/{dispute_id}/review", response_model=DisputeAccepted)
    async def review_dispute(dispute_id: str, body: HumanReview) -> DisputeAccepted:
        graph_instance = await run_in_threadpool(get_graph)
        config = _thread_config(dispute_id)
        snapshot = graph_instance.get_state(config)
        if not snapshot.values:
            raise HTTPException(status_code=404, detail="Dispute not found")
        if not snapshot.next:
            raise HTTPException(status_code=409, detail="Dispute is not waiting for review")
        result = await run_in_threadpool(
            graph_instance.invoke,
            Command(resume=body.model_dump(mode="json", exclude_none=True)),
            config,
        )
        return _snapshot_response(dispute_id, result)

    return api


app = create_app()
