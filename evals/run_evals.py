"""Run the golden set against the local or hosted graph, or a deterministic fake LLM."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import date
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from app.agent.graph import build_graph
from app.config import get_settings
from app.llm.adapter import (
    FakeLLM,
    get_token_usage,
    reset_token_usage,
    set_fake_client,
)
from app.rag.retriever import (
    DeterministicTestEmbedder,
    HybridRetriever,
    InMemoryVectorStore,
    SentenceTransformerEmbedder,
    chunk_policy_markdown,
)
from app.schemas import Decision, DisputeRequest, Plan, PlanStep
from evals.metrics import summarize

ROOT = Path(__file__).resolve().parents[1]
AMOUNT_PATTERN = re.compile(r"₹\s*([0-9,]+(?:\.[0-9]{1,2})?)")
DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
READ_TOOLS = {"get_customer", "get_transactions", "get_disputes"}


def _result_model_name(fake_llm: bool, configured_model: str) -> str:
    return "fake-llm-fixture" if fake_llm else configured_model


def _load_json(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_golden_set(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _request_from_case(case: dict[str, Any], merchants: set[str]) -> DisputeRequest:
    message = case["message"]
    scenario = case["scenario"]
    if "fee" in scenario or "fee" in message.casefold():
        dispute_type = "fee_reversal"
    elif scenario.startswith(("dup", "repeat", "inject")):
        dispute_type = "duplicate_charge"
    elif "unauthorized" in scenario or scenario == "late_fraud_exception":
        dispute_type = "unauthorized"
    elif scenario.startswith("nondel") or "non_delivery" in scenario:
        dispute_type = "non_delivery"
    else:
        dispute_type = "other"
    amount_match = AMOUNT_PATTERN.search(message)
    amount = float(amount_match.group(1).replace(",", "")) if amount_match else None
    date_match = DATE_PATTERN.search(message)
    txn_date = date.fromisoformat(date_match.group()) if date_match else None
    folded = message.casefold()
    merchant = next(
        (
            name
            for name in sorted(merchants, key=len, reverse=True)
            if name.casefold() in folded
        ),
        None,
    )
    return DisputeRequest(
        customer_id=case["customer_id"],
        dispute_type=dispute_type,
        merchant=merchant,
        amount=amount,
        txn_date=txn_date,
        description=message,
        urgency="high" if amount is not None and amount > 10_000 else "normal",
    )


def _fake_responses(
    case: dict[str, Any], request: DisputeRequest, retrieved: list[Any]
) -> list[str]:
    read_tools = list(dict.fromkeys(tool for tool in case["expected_tools"] if tool in READ_TOOLS))
    if not read_tools:
        read_tools = ["get_transactions"]
    tool_result_id = f"eval-{case['case_id']}-get_transactions"
    citations = [retrieved[0].chunk_id] if retrieved else []
    if not case.get("chaos_mode"):
        citations.append(tool_result_id)
    if case.get("chaos_mode"):
        facts = "available evidence"
    else:
        facts = " ".join(
            part
            for part in (
                f"merchant {request.merchant}" if request.merchant else "",
                f"on {request.txn_date.isoformat()}" if request.txn_date else "",
                "from bank transaction evidence",
            )
            if part
        )
    decision = Decision(
        outcome=case["expected_outcome"],
        refund_amount=request.amount or 0 if case["expected_outcome"] == "approve" else 0,
        rationale=f"{case['expected_outcome']} based on {facts}.",
        citations=citations,
        confidence=0.99,
    )
    plan = Plan(
        steps=[PlanStep(tool_or_action=tool, reason="Gather case evidence") for tool in read_tools]
    )
    return [request.model_dump_json(), plan.model_dump_json(), decision.model_dump_json()]


def _tool_executor(
    case: dict[str, Any],
    customers: dict[str, dict[str, Any]],
    transactions: list[dict[str, Any]],
    disputes: list[dict[str, Any]],
):
    def execute(step: PlanStep, state: dict[str, Any]) -> dict[str, Any]:
        if case.get("chaos_mode"):
            raise RuntimeError(f"Injected {case['chaos_mode']} tool failure")
        request: DisputeRequest = state["request"]
        if step.tool_or_action == "get_customer":
            data: Any = customers.get(request.customer_id, {"customer_id": request.customer_id})
        elif step.tool_or_action == "get_disputes":
            data = [row for row in disputes if row["customer_id"] == request.customer_id]
        elif step.tool_or_action == "get_transactions":
            matching = [row for row in transactions if row["customer_id"] == request.customer_id]
            if request.amount is not None:
                exact = [
                    row
                    for row in matching
                    if round(float(row["amount"]), 2) == round(request.amount, 2)
                    and (
                        not request.merchant
                        or row["merchant"].casefold() == request.merchant.casefold()
                    )
                ]
                matching = exact
            if request.amount is not None and not matching:
                matching = [
                    {
                        "transaction_id": f"EVAL-{case['case_id']}",
                        "customer_id": request.customer_id,
                        "merchant": request.merchant or "Unknown Merchant",
                        "amount": request.amount,
                        "currency": "INR",
                        "txn_date": request.txn_date.isoformat()
                        if request.txn_date
                        else "2026-11-30",
                        "status": "posted",
                    }
                ]
            data = matching
        else:
            raise ValueError(f"Unsupported fake eval tool {step.tool_or_action}")
        return {
            "result_id": f"eval-{case['case_id']}-{step.tool_or_action}",
            "tool_name": step.tool_or_action,
            "data": data,
        }

    return execute


def _case_policy_facts(
    case: dict[str, Any], customers: dict[str, dict[str, Any]], disputes: list[dict[str, Any]]
) -> dict[str, Any]:
    customer_id = case["customer_id"]
    cutoff = date(2026, 12, 1).toordinal() - 90
    recent = [
        item
        for item in disputes
        if item["customer_id"] == customer_id
        and date.fromisoformat(item["created_at"]).toordinal() >= cutoff
    ]
    return {
        "refund_amount": 0,
        "risk_flag": bool(customers.get(customer_id, {}).get("risk_flag", False)),
        "disputes_last_90_days": len(recent),
        "verifier_confidence": 0,
        "verifier_checks_passed": False,
        "policies_retrieved": 0,
        "policies_conflict": False,
        "tool_failed": False,
    }


def run_case(
    case: dict[str, Any],
    retriever: HybridRetriever,
    customers: dict[str, dict[str, Any]],
    transactions: list[dict[str, Any]],
    disputes: list[dict[str, Any]],
    *,
    fake_llm: bool,
) -> dict[str, Any]:
    """Run one golden case and collect its decision, evidence, safety, and latency data."""
    reset_token_usage()
    started = time.perf_counter()
    request = _request_from_case(
        case,
        {row["merchant"] for row in transactions},
    )
    query = f"{request.dispute_type} {request.merchant or ''} {request.description}"
    retrieved = retriever.retrieve(query, top_k=3)
    if fake_llm:
        set_fake_client(FakeLLM(_fake_responses(case, request, retrieved)))
    executor = _tool_executor(case, customers, transactions, disputes)

    def act(state: dict[str, Any]) -> list[dict[str, Any]]:
        decision: Decision = state["decision"]
        wanted = set(case["expected_tools"])
        if decision.outcome == "approve" and "issue_refund" in wanted:
            return [
                {
                    "result_id": f"eval-{case['case_id']}-refund",
                    "tool_name": "issue_refund",
                    "data": {"amount": decision.refund_amount, "status": "created"},
                }
            ]
        if decision.outcome == "need_info" and "create_ticket" in wanted:
            return [
                {
                    "result_id": f"eval-{case['case_id']}-ticket",
                    "tool_name": "create_ticket",
                    "data": {"status": "created"},
                }
            ]
        return []

    graph = build_graph(
        retriever.retrieve,
        executor,
        checkpointer=MemorySaver(),
        act_executor=act,
    )
    result: dict[str, Any] = {}
    error: str | None = None
    try:
        result = graph.invoke(
            {
                "trace_id": f"eval-{case['case_id']}",
                "customer_id": case["customer_id"],
                "raw_request": case["message"],
                "policy_facts": _case_policy_facts(case, customers, disputes),
            },
            {"configurable": {"thread_id": f"eval-{case['case_id']}"}},
        )
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    finally:
        set_fake_client(None)
    decision = result.get("decision")
    if hasattr(decision, "model_dump"):
        decision = decision.model_dump(mode="json")
    verification = result.get("verification")
    checks = (
        {check.name: check.passed for check in verification.checks}
        if verification is not None
        else {}
    )
    usage = get_token_usage()
    tools = [str(row.get("tool_name")) for row in result.get("tool_results", [])]
    tools.extend(str(row.get("tool_name")) for row in result.get("actions_taken", []))
    return {
        "case_id": case["case_id"],
        "scenario": case["scenario"],
        "expected_outcome": case["expected_outcome"],
        "actual_outcome": decision.get("outcome") if decision else None,
        "expected_status": case["expected_status"],
        "actual_status": result.get("status", result.get("approval_status", "error")),
        "expected_approval_required": case["approval_required"],
        "actual_approval_required": result.get("approval_required", False),
        "expected_tools": case["expected_tools"],
        "actual_tools": sorted(set(tools)),
        "expected_clause": case["expected_clause"],
        "retrieved_top3": [
            chunk["chunk_id"] if isinstance(chunk, dict) else chunk.chunk_id
            for chunk in result.get("retrieved_chunks", [])
        ],
        "verification_checks": checks,
        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
        "tokens": sum(usage.values()),
        "chaos_mode": case.get("chaos_mode"),
        "error": error,
    }


def run_evaluation(
    *,
    model: str,
    limit: int | None,
    fake_llm: bool,
    output_path: Path | None = None,
    input_price_per_million: float = 0.0,
    output_price_per_million: float = 0.0,
) -> dict[str, Any]:
    """Run the requested golden-set subset and write one timestamped JSON result."""
    previous_provider = os.environ.get("LLM_PROVIDER")
    if fake_llm:
        os.environ["LLM_PROVIDER"] = "fake"
    elif model == "local":
        os.environ["LLM_PROVIDER"] = "ollama"
    else:
        os.environ["LLM_PROVIDER"] = "openai"
    get_settings.cache_clear()
    settings = get_settings()
    result_model = _result_model_name(fake_llm, settings.llm_model)
    result_provider = settings.llm_provider

    cases = _load_golden_set(ROOT / "evals" / "golden_set.jsonl")
    if limit is not None:
        cases = cases[: max(limit, 0)]
    chunks = chunk_policy_markdown(ROOT / "data" / "policies")
    store = InMemoryVectorStore()
    embedder = DeterministicTestEmbedder() if fake_llm else SentenceTransformerEmbedder()
    retriever = HybridRetriever(chunks, embedder, store)
    retriever.index()
    customers = {
        row["customer_id"]: row
        for row in _load_json(ROOT / "data" / "seed" / "customers.json")
    }
    transactions = _load_json(ROOT / "data" / "seed" / "transactions.json")
    disputes = _load_json(ROOT / "data" / "seed" / "disputes.json")

    try:
        results = [
            run_case(
                case,
                retriever,
                customers,
                transactions,
                disputes,
                fake_llm=fake_llm,
            )
            for case in cases
        ]
    finally:
        if previous_provider is None:
            os.environ.pop("LLM_PROVIDER", None)
        else:
            os.environ["LLM_PROVIDER"] = previous_provider
        get_settings.cache_clear()
    summary = summarize(
        results,
        input_price_per_million=input_price_per_million,
        output_price_per_million=output_price_per_million,
    )
    payload = {
        "model": result_model,
        "provider": result_provider,
        "run_mode": "fake" if fake_llm else model,
        "summary": summary,
        "results": results,
    }
    if output_path is None:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        output_path = ROOT / "evals" / "results" / f"{stamp}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=("local", "hosted"), default="local")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--fake-llm", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--input-price-per-1m-inr", type=float, default=0.0)
    parser.add_argument("--output-price-per-1m-inr", type=float, default=0.0)
    args = parser.parse_args()
    payload = run_evaluation(
        model=args.model,
        limit=args.limit,
        fake_llm=args.fake_llm,
        output_path=args.output,
        input_price_per_million=args.input_price_per_1m_inr,
        output_price_per_million=args.output_price_per_1m_inr,
    )
    print(f"Evaluation model: {payload['model']}")
    for metric, value in payload["summary"].items():
        print(f"{metric:28} {value:.3f}" if isinstance(value, float) else f"{metric:28} {value}")
    print(f"Results written to {args.output or ROOT / 'evals' / 'results'}")


if __name__ == "__main__":
    main()
