# Bank Dispute & Refund Resolution Agent

A local demo service that reads natural-language bank dispute requests, gathers mock bank evidence, retrieves numbered policy clauses, verifies a proposed decision, and pauses for human review when deterministic rules require it.

The project is designed to run locally without paid cloud infrastructure. Docker Compose runs Postgres with pgvector, the mock bank API, policy ingestion, the FastAPI service, and a Streamlit approval console. The LLM can be Ollama on the host, or an OpenAI-compatible hosted endpoint such as Gemini when its free allowance is available.

## What it demonstrates

- Typed intake, planning, and decision outputs validated with Pydantic schemas.
- Hybrid policy retrieval from clause-sized chunks stored in pgvector.
- Bank evidence gathering through a typed tool registry with retries, timeouts, a circuit breaker, and idempotency keys.
- Human approval decided by plain Python rules. Refund and ticket side effects run only after the approval gate.
- A deterministic verifier that checks citations and bank facts before approval.
- LangGraph checkpointing so a pending review is stored in Postgres.
- A 40-case golden set, fake-LLM mode, and CI checks that do not need network access or an LLM.

## Architecture

```mermaid
flowchart LR
    C[Customer request] --> I[Intake and planner]
    I --> R[Policy retrieval]
    R --> B[Mock bank evidence]
    B --> D[Decision]
    D --> V[Deterministic verifier]
    V --> G{Python policy gate}
    G -->|Review needed| H[Streamlit approval console]
    H -->|Approve, edit, reject| A[Action node]
    G -->|No review needed| A
    A --> P[(Postgres checkpoint and pgvector)]
    A --> O[API response]
```

The LLM proposes typed outputs. It does not choose approval requirements or execute side effects. Every failure path escalates or returns an error status instead of silently guessing.

## Run locally

Requirements: Docker Desktop or OrbStack, Git, and (if using the hosted model) a Gemini API key. The first build downloads Python dependencies and the BGE-small embedding model, so allow time and disk space for that initial setup.

1. Copy `.env.example` to `.env`.
2. Keep the Ollama settings for local inference, or edit `.env` with the optional Gemini settings below.
3. Start the stack:

   ```bash
   docker compose up --build
   ```

4. Wait for the API health check and policy-ingestion job. Open the approval console at <http://localhost:8501>; the API is at <http://localhost:8000> and its interactive docs are at <http://localhost:8000/docs>.

The Compose API uses `host.docker.internal` to reach Ollama running on the host. Pull the default model once on the host if needed:

```bash
ollama pull qwen2.5:3b-instruct
```

For an OpenAI-compatible hosted model, set these values in `.env` and put the key in that local, git-ignored file:

```dotenv
LLM_PROVIDER=openai
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-2.5-flash
LLM_API_KEY=your-Gemini-key
```

The hosted provider may have quotas or change its free allowance. Local Ollama is the no-cloud-cost option. Do not commit `.env` or expose the local demo API to the public internet.

### Try the API

Check the service:

```bash
curl http://localhost:8000/health
```

Submit a dispute:

```bash
curl -X POST http://localhost:8000/disputes \
  -H 'Content-Type: application/json' \
  -d '{"customer_id":"CUST-001","message":"I was charged twice by Northwind for ₹1200 on 2026-11-20. Please investigate."}'
```

The response includes a `dispute_id`, status, proposed decision, verification checks, cited policy chunks, bank tool results, and any actions taken. Fetch a case with `GET /disputes/{dispute_id}`. The approval console lists pending cases; the review endpoint is `POST /disputes/{dispute_id}/review` with an action of `approve`, `edit`, or `reject`.

The mock bank API is available locally at <http://localhost:8001/docs>. For resilience demos, set `CHAOS_MODE` as supported by `mock_bank_api` and restart the Compose stack.

Stop the stack with `Ctrl+C`. `docker compose down` stops and removes the containers while preserving the named Postgres volume. `docker compose down -v` also deletes the local database and its review checkpoints.

## Evals and development checks

The fake mode uses deterministic fixtures and does not call Ollama, Gemini, or the network:

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m evals.run_evals --fake-llm --limit 5
.venv/bin/python -m evals.run_evals --fake-llm
.venv/bin/pytest
.venv/bin/ruff check .
```

Eval output is written under `evals/results/`. CI runs Ruff, the unit suite, and a five-case fake-LLM eval.

### Recorded fake-mode results

These measurements use the 40-case golden set with the offline deterministic embedder. They test the harness and deterministic pipeline, not local or hosted model quality.

| Metric | Before targeted verifier change | After |
|---|---:|---:|
| Task success | 100% | 100% |
| Approval accuracy | 100% | 100% |
| Tool-call accuracy | 100% | 100% |
| Retrieval recall@3 | 37.5% | 37.5% |
| Faithfulness | 85% | 92.5% |
| Hallucination rate | 15% | 7.5% |
| Failure recovery | 100% | 100% |

The improvement made verifier faithfulness scoring focus on citation and factual grounding checks, including explicit merchant claims. Artifacts are stored in `evals/results/`; the baseline is `20261201T165151Z.json`. Retrieval recall in fake mode is intentionally not a measure of the BGE embedding model's retrieval quality.

## Decisions and limitations

- Approval, amount, eligibility, and side-effect boundaries are deterministic Python code.
- The LLM adapter is the only provider integration point. Prompts live in `app/agent/prompts/`.
- The cloud deployment milestone was cut using the project's stated cut list to avoid paid infrastructure. The supported demo path is local Docker Compose.
- The local/hosted model comparison remains unmeasured because Ollama and hosted credentials were unavailable during the recorded eval run. The fake-mode table must not be presented as model quality.
- Postgres-backed restart behavior and the full multi-container demo need a running Docker daemon; the Docker Compose configuration parses, but the stack could not be launched in the current environment.
- The mock bank and demo API have no production authentication. Use them only for local development and demos.

## Repository map

- `app/agent/` — LangGraph state, nodes, and prompts
- `app/guardrails/` — deterministic policy gate and verifier
- `app/rag/` — policy chunking, embeddings, and pgvector retrieval
- `app/tools/` — typed mock-bank registry and resilience behavior
- `mock_bank_api/` — synthetic bank data and API
- `ui/approval_app.py` — human review console
- `evals/` — golden cases, metrics, and runner
- `PLAN.md` — milestone checklist and deviations log
