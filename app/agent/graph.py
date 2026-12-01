"""LangGraph assembly for the dispute analysis path."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph

from app.agent.nodes.act import ActExecutor, make_act_node
from app.agent.nodes.decide import decide_node
from app.agent.nodes.execute import Executor, make_execute_node
from app.agent.nodes.intake import intake_node
from app.agent.nodes.planner import planner_node
from app.agent.nodes.policy_gate import policy_gate_node
from app.agent.nodes.retrieve import Retriever, make_retrieve_node
from app.agent.nodes.review import review_node
from app.agent.nodes.verify import verify_node
from app.agent.state import AgentState


def build_graph(
    retriever: Retriever,
    executor: Executor,
    *,
    checkpointer: Any = None,
    act_executor: ActExecutor | None = None,
) -> Any:
    """Build the analysis graph with policy, human-review, and action gates."""
    graph = StateGraph(AgentState)
    graph.add_node("intake", intake_node)
    graph.add_node("planner", planner_node)
    graph.add_node("retrieve", make_retrieve_node(retriever))
    graph.add_node("execute", make_execute_node(executor))
    graph.add_node("decide", decide_node)
    graph.add_node("verify", verify_node)
    graph.add_node("policy_gate", policy_gate_node)
    graph.add_node("review", review_node)
    graph.add_node("act", make_act_node(act_executor))
    graph.add_edge(START, "intake")
    def continue_if_valid(state: AgentState) -> str:
        return END if state.get("status") == "escalated" else "continue"

    graph.add_conditional_edges(
        "intake", continue_if_valid, {"continue": "planner", END: END}
    )
    graph.add_conditional_edges(
        "planner", continue_if_valid, {"continue": "retrieve", END: END}
    )
    graph.add_edge("retrieve", "execute")
    graph.add_edge("execute", "decide")
    graph.add_conditional_edges(
        "decide", continue_if_valid, {"continue": "verify", END: END}
    )
    graph.add_edge("verify", "policy_gate")
    graph.add_edge("policy_gate", "review")
    graph.add_conditional_edges(
        "review",
        lambda state: "act"
        if state.get("approval_status") in {"not_required", "approved", "approved_with_edits"}
        else END,
        {"act": "act", END: END},
    )
    graph.add_edge("act", END)
    return graph.compile(checkpointer=checkpointer)


@contextmanager
def postgres_checkpointer(database_url: str) -> Iterator[PostgresSaver]:
    """Yield an initialized PostgreSQL checkpointer for persistent graph runs."""
    with PostgresSaver.from_conn_string(database_url) as saver:
        saver.setup()
        yield saver
