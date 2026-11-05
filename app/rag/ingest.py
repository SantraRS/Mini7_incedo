"""Embed policy clauses and store them in the configured pgvector database."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.rag.retriever import (
    HybridRetriever,
    PolicyChunk,
    SentenceTransformerEmbedder,
    chunk_policy_markdown,
)


class PgVectorStore:
    """Postgres/pgvector implementation of the policy chunk store."""

    def __init__(self, database_url: str) -> None:
        import psycopg

        self.connection: Any = psycopg.connect(database_url)

    def ensure_schema(self) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cursor.execute(
                """CREATE TABLE IF NOT EXISTS policy_chunks (
                    chunk_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding vector(384) NOT NULL
                )"""
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS policy_chunks_embedding_idx "
                "ON policy_chunks USING hnsw (embedding vector_cosine_ops)"
            )
        self.connection.commit()
        from pgvector.psycopg import register_vector

        register_vector(self.connection)

    def replace(self, chunks: Sequence[PolicyChunk], vectors: Sequence[list[float]]) -> None:
        from pgvector import Vector

        if any(len(vector) != 384 for vector in vectors):
            raise ValueError("bge-small-en-v1.5 embeddings must have 384 dimensions")
        with self.connection.cursor() as cursor:
            cursor.execute("TRUNCATE TABLE policy_chunks")
            cursor.executemany(
                "INSERT INTO policy_chunks (chunk_id, title, content, embedding) "
                "VALUES (%s, %s, %s, %s)",
                [
                    (chunk.chunk_id, chunk.title, chunk.text, Vector(vector))
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ],
            )
        self.connection.commit()

    def search(self, vector: list[float], limit: int) -> list[PolicyChunk]:
        from pgvector import Vector

        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT chunk_id, title, content FROM policy_chunks "
                "ORDER BY embedding <=> %s LIMIT %s",
                (Vector(vector), limit),
            )
            return [PolicyChunk(chunk_id=row[0], title=row[1], text=row[2]) for row in cursor]


def ingest(policy_dir: str, database_url: str | None = None) -> int:
    chunks = chunk_policy_markdown(Path(policy_dir))
    embedder = SentenceTransformerEmbedder()
    store = PgVectorStore(database_url or get_settings().database_url)
    try:
        store.ensure_schema()
        HybridRetriever(chunks, embedder, store).index()
    finally:
        store.connection.close()
    return len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy-dir", default="data/policies")
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args()
    count = ingest(args.policy_dir, args.database_url)
    print(
        f"Indexed {count} policy clauses in pgvector using {SentenceTransformerEmbedder.__name__}."
    )


if __name__ == "__main__":
    main()
