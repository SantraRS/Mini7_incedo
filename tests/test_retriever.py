"""Offline tests for policy chunking and hybrid clause retrieval."""

from pathlib import Path

from app.rag.retriever import (
    DeterministicTestEmbedder,
    HybridRetriever,
    InMemoryVectorStore,
    chunk_policy_markdown,
)

POLICY_DIR = Path(__file__).resolve().parents[1] / "data" / "policies"
QUESTIONS = [
    ("How do I reverse a duplicate settled debit?", "POL-DUP-2.1"),
    ("The second transaction is still pending; can I dispute it?", "POL-DUP-3.1"),
    ("What if the merchant already posted a credit?", "POL-DUP-2.2"),
    ("What is the process for purchases not delivered on time?", "POL-NONDEL-1.1"),
    (
        "How should the bank review liability for an unauthorized card or UPI payment?",
        "POL-UNAUTH-2.1",
    ),
    ("What should I send for a missing delivery claim?", "POL-NONDEL-1.2"),
    ("Can an overdraft fee charged in error be reversed?", "POL-FEE-1.2"),
    ("Is a refund above ten thousand rupees approved automatically?", "POL-LIMIT-2.1"),
    ("I found fraud after the 30 day window; can my case be reviewed?", "POL-TIME-2.1"),
    ("What bank record proves the posted amount of a transaction?", "POL-EVID-2.1"),
]


def make_retriever() -> HybridRetriever:
    chunks = chunk_policy_markdown(POLICY_DIR)
    embedder = DeterministicTestEmbedder()
    store = InMemoryVectorStore()
    retriever = HybridRetriever(chunks, embedder, store)
    retriever.index()
    return retriever


def test_policy_chunks_keep_citation_ids_and_clause_text() -> None:
    chunks = chunk_policy_markdown(POLICY_DIR)

    assert len(list(POLICY_DIR.glob("*.md"))) == 8
    assert len(chunks) >= 30
    assert all(chunk.chunk_id.startswith("POL-") for chunk in chunks)
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert any("₹10,000" in chunk.text for chunk in chunks)


def test_retrieval_acceptance_questions_have_expected_clause_in_top_three() -> None:
    retriever = make_retriever()
    hits = [
        expected_id in {chunk.chunk_id for chunk in retriever.retrieve(question, top_k=3)}
        for question, expected_id in QUESTIONS
    ]

    assert sum(hits) >= 8, f"{sum(hits)}/10 expected clauses found in top 3: {hits}"


def test_empty_query_returns_no_results() -> None:
    assert make_retriever().retrieve("  ") == []
