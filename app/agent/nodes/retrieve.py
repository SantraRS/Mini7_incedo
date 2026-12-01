"""Policy retrieval node."""

import logging
from collections.abc import Callable

from app.agent.state import AgentState
from app.rag.retriever import PolicyChunk

Retriever = Callable[[str], list[PolicyChunk]]
logger = logging.getLogger(__name__)


def make_retrieve_node(retriever: Retriever):
    """Bind a configured policy retriever to a graph node."""

    def retrieve_node(state: AgentState) -> dict[str, list[dict[str, str]]]:
        request = state["request"]
        query = f"{request.dispute_type} {request.merchant or ''} {request.description}"
        chunks = retriever(query)
        rows = [chunk.__dict__ for chunk in chunks]
        logger.info(
            "agent_node",
            extra={
                "trace_id": state.get("trace_id", ""),
                "node": "retrieve",
                "input_summary": request.dispute_type,
                "output_summary": f"{len(rows)} policy chunks",
            },
        )
        return {"retrieved_chunks": rows}

    return retrieve_node
