"""Clause-level policy retrieval with vector search and BM25 reciprocal-rank fusion."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from rank_bm25 import BM25Okapi

CLAUSE_HEADING = re.compile(r"^###\s+(POL-[A-Z]+-\d+\.\d+):\s*(.+)$")
TOKEN = re.compile(r"[a-z0-9₹]+", re.IGNORECASE)
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


@dataclass(frozen=True)
class PolicyChunk:
    """A policy clause with a stable citation ID and its searchable text."""

    chunk_id: str
    title: str
    text: str


class Embedder(Protocol):
    """Small interface implemented by the production and test embedders."""

    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


class ChunkStore(Protocol):
    """Vector index backend required by hybrid retrieval."""

    def replace(self, chunks: Sequence[PolicyChunk], vectors: Sequence[list[float]]) -> None: ...

    def search(self, vector: list[float], limit: int) -> list[PolicyChunk]: ...


def chunk_policy_markdown(policy_dir: Path) -> list[PolicyChunk]:
    """Split policy Markdown at numbered clause headings; retain each clause ID."""
    chunks: list[PolicyChunk] = []
    for path in sorted(policy_dir.glob("*.md")):
        active_id: str | None = None
        active_title = ""
        body: list[str] = []

        def flush(chunk_id: str | None, title: str, lines: list[str]) -> None:
            if chunk_id is None:
                return
            clause_text = "\n".join(part.strip() for part in lines if part.strip()).strip()
            chunks.append(
                PolicyChunk(
                    chunk_id=chunk_id,
                    title=title,
                    text=f"{chunk_id}: {title}\n{clause_text}".strip(),
                )
            )

        for line in path.read_text(encoding="utf-8").splitlines():
            match = CLAUSE_HEADING.match(line.strip())
            if match:
                flush(active_id, active_title, body)
                active_id, active_title = match.groups()
                body = []
            elif active_id is not None:
                body.append(line)
        flush(active_id, active_title, body)
    return chunks


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN.findall(text)]


class SentenceTransformerEmbedder:
    """CPU sentence-transformer encoder; import the model package only when needed."""

    def __init__(self, model_name: str = EMBEDDING_MODEL) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name, device="cpu")

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = self.model.encode(list(texts), normalize_embeddings=True)
        return vectors.tolist()


class HybridRetriever:
    """Fuse pgvector and BM25 rankings with reciprocal-rank fusion."""

    def __init__(
        self,
        chunks: Sequence[PolicyChunk],
        embedder: Embedder,
        store: ChunkStore,
        *,
        rrf_k: int = 60,
    ) -> None:
        if not chunks:
            raise ValueError("At least one policy clause is required")
        self.chunks = list(chunks)
        self.embedder = embedder
        self.store = store
        self.rrf_k = rrf_k
        self._bm25 = BM25Okapi([tokenize(f"{c.chunk_id} {c.title} {c.text}") for c in chunks])

    def index(self) -> None:
        vectors = self.embedder.encode([chunk.text for chunk in self.chunks])
        self.store.replace(self.chunks, vectors)

    def retrieve(self, question: str, *, top_k: int = 3) -> list[PolicyChunk]:
        """Return unique clauses ordered by fused vector and lexical relevance."""
        if top_k < 1:
            return []
        query = question.strip()
        if not query:
            return []
        vector = self.embedder.encode([query])[0]
        vector_hits = self.store.search(vector, max(top_k * 3, 10))
        scores = self._bm25.get_scores(tokenize(query))
        bm25_indices = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
        chunk_by_id = {chunk.chunk_id: chunk for chunk in self.chunks}
        fused: dict[str, float] = {}

        for rank, chunk in enumerate(vector_hits, start=1):
            fused[chunk.chunk_id] = fused.get(chunk.chunk_id, 0.0) + 1 / (self.rrf_k + rank)
        for rank, index in enumerate(bm25_indices[: max(top_k * 3, 10)], start=1):
            chunk_id = self.chunks[index].chunk_id
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1 / (self.rrf_k + rank)

        ordered_ids = sorted(fused, key=lambda chunk_id: fused[chunk_id], reverse=True)
        return [chunk_by_id[chunk_id] for chunk_id in ordered_ids[:top_k]]


class InMemoryVectorStore:
    """Tiny exact cosine-search store for tests; production uses pgvector."""

    def __init__(self) -> None:
        self.rows: list[tuple[PolicyChunk, list[float]]] = []

    def replace(self, chunks: Sequence[PolicyChunk], vectors: Sequence[list[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("Each clause must have exactly one vector")
        self.rows = list(zip(chunks, vectors, strict=True))

    def search(self, vector: list[float], limit: int) -> list[PolicyChunk]:
        import math

        def cosine(left: list[float], right: list[float]) -> float:
            denominator = math.sqrt(sum(v * v for v in left) * sum(v * v for v in right))
            if denominator == 0:
                return 0.0
            return sum(a * b for a, b in zip(left, right, strict=True)) / denominator

        return [
            chunk
            for chunk, _ in sorted(
                self.rows,
                key=lambda row: cosine(vector, row[1]),
                reverse=True,
            )[:limit]
        ]


class DeterministicTestEmbedder:
    """Hash-token vectors used only for offline retrieval tests."""

    def __init__(self, dimensions: int = 256) -> None:
        self.dimensions = dimensions

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        import hashlib

        vectors: list[list[float]] = []
        for text in texts:
            vector = [0.0] * self.dimensions
            for token in set(tokenize(text)):
                digest = hashlib.blake2b(token.encode(), digest_size=8).digest()
                index = int.from_bytes(digest[:4], "big") % self.dimensions
                vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
            vectors.append(vector)
        return vectors
