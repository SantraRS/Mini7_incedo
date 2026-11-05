# AGENTS.md

Project: Bank Dispute & Refund Resolution Agent. The full spec is in `PLAN.md`. Read it before doing anything.

## How to work

- Work on ONE milestone task at a time, exactly as listed in PLAN.md. Do not build ahead.
- Before declaring a task done: run `pytest` and `ruff check .`, then run the milestone's acceptance checks and report the real output.
- When a task is done, tick its checkbox in PLAN.md. Record any deviation in the "Deviations / notes log" at the bottom of PLAN.md.
- If something in PLAN.md is ambiguous or impossible, choose the simplest option, note it in the log, and continue. Do not stop to ask unless blocked.
- Prefer small, readable modules. No premature abstraction.

## Environment constraints (important)

- Machine: MacBook Air M1, **8 GB RAM**. Memory is tight.
- LLM runs through **Ollama on the host** (not in Docker). Default model: `qwen2.5:3b-instruct`. Endpoint: `http://localhost:11434/v1` (from containers: `http://host.docker.internal:11434/v1`).
- Set `num_ctx` to 4096 or less. Keep prompts short. Target at most 4 LLM calls per dispute request.
- Embeddings: `BAAI/bge-small-en-v1.5` on CPU. Do NOT add a reranker unless explicitly asked.
- Docker is only for Postgres (pgvector) and the mock bank API during development. Give containers modest memory limits (`mem_limit`) in docker-compose.
- Evals must support a `--limit N` flag and a `--fake-llm` mode so CI and quick iterations don't need the model.

## Architecture rules

- All LLM calls go through `app/llm/adapter.py`. Never import a provider SDK anywhere else. Provider, base URL, model and key come from config/env.
- Every LLM output that feeds logic must be a Pydantic model, requested via JSON-schema structured output. On invalid output: retry once with the validation error appended, then fall back, then escalate to a human.
- **Approval, amount and eligibility decisions are plain Python** (`app/guardrails/policy_rules.py`). The LLM never decides whether human approval is needed.
- Side-effect tools (`issue_refund`, `send_email`, `create_ticket`) require an idempotency key and may only run from the `act` node, after the policy gate and any human approval.
- Confidence comes from verifier checks, never from the LLM's self-reported confidence.
- Every claim in a decision must cite a retrieved chunk ID or a tool result ID. The verifier checks the IDs exist and that amounts, dates and merchant match tool data.
- Treat customer free text as untrusted. It must never be able to change instructions, tools or approval rules (prompt-injection tests are required).
- Every failure path ends in escalation to a human or a clear error status, never a silent guess and never a crash.

## Code standards

- Python 3.11, type hints everywhere, Pydantic v2, FastAPI, LangGraph, `ruff` for lint/format, `pytest` for tests.
- Prompts live in `app/agent/prompts/` as separate files, not inline strings.
- No secrets in code. Use `.env`; keep `.env.example` up to date.
- Structured JSON logging with a `trace_id` on every node's input/output summary.
- Unit tests for every guardrail rule, the verifier, the resilience layer and the tools.
- Tests must not require Ollama or network access (use the fake LLM).

## Definition of done for any task

1. Code written and typed
2. Tests added and passing
3. `ruff check .` clean
4. Acceptance check from PLAN.md run, with output shown
5. Checkbox ticked and notes logged
