"""API route tests using a small in-memory graph double."""

from concurrent.futures import ThreadPoolExecutor
from time import sleep
from types import SimpleNamespace

from fastapi.testclient import TestClient
from langgraph.types import Command

from app import main as api_module
from app.main import create_app


class FakeGraph:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.next: tuple[str, ...] = ()
        self.dispute_id = ""
        self.checkpointer = self

    def list(self, config, *, limit=None):
        if not self.dispute_id:
            return iter(())
        checkpoint = SimpleNamespace(
            config={"configurable": {"thread_id": self.dispute_id}},
            checkpoint={"channel_values": self.values},
        )
        return iter([checkpoint])

    def invoke(self, input_value, config):
        self.dispute_id = config["configurable"]["thread_id"]
        if isinstance(input_value, Command):
            review = input_value.resume
            assert isinstance(review, dict)
            action = review["action"]
            self.values["approval_status"] = "rejected" if action == "reject" else "approved"
            self.values["actions_taken"] = [] if action == "reject" else [{"refund_id": "R-1"}]
            self.next = ()
        else:
            self.values = {
                **input_value,
                "approval_required": True,
                "approval_reasons": ["high amount"],
                "approval_status": "pending",
                "decision": None,
                "actions_taken": [],
            }
            self.next = ("review",)
        return self.values

    def get_state(self, config):
        return SimpleNamespace(values=self.values, next=self.next)


def test_dispute_submission_status_and_review_routes() -> None:
    client = TestClient(create_app(FakeGraph()))

    assert client.get("/health").json() == {"status": "ok"}
    submitted = client.post(
        "/disputes", json={"customer_id": "C-1", "message": "Charged twice"}
    )
    dispute_id = submitted.json()["dispute_id"]

    assert submitted.status_code == 202
    assert submitted.json()["status"] == "pending"
    listed = client.get("/disputes")
    assert listed.status_code == 200
    assert [case["dispute_id"] for case in listed.json()] == [dispute_id]
    assert client.get(f"/disputes/{dispute_id}").json()["approval_reasons"] == ["high amount"]

    reviewed = client.post(
        f"/disputes/{dispute_id}/review", json={"action": "approve"}
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "approved"
    assert reviewed.json()["actions_taken"] == [{"refund_id": "R-1"}]
    assert client.post(
        f"/disputes/{dispute_id}/review", json={"action": "approve"}
    ).status_code == 409


def test_missing_dispute_returns_not_found() -> None:
    client = TestClient(create_app(FakeGraph()))

    assert client.get("/disputes/missing").status_code == 404
    assert client.post(
        "/disputes/missing/review", json={"action": "approve"}
    ).status_code == 404


def test_concurrent_cold_start_initializes_postgres_checkpointer_once(monkeypatch) -> None:
    class FakeStore:
        def __init__(self, database_url: str) -> None:
            self.connection = SimpleNamespace(close=lambda: None)

        def ensure_schema(self) -> None:
            return None

    class FakeSaverContext:
        def __enter__(self):
            sleep(0.05)
            return SimpleNamespace(list=lambda _config, limit=None: iter(()))

        def __exit__(self, *_args) -> None:
            return None

    setup_calls = 0

    def create_saver(_database_url: str) -> FakeSaverContext:
        nonlocal setup_calls
        setup_calls += 1
        return FakeSaverContext()

    monkeypatch.setattr(api_module, "get_settings", lambda: SimpleNamespace(database_url="db"))
    monkeypatch.setattr(api_module, "PgVectorStore", FakeStore)
    monkeypatch.setattr(api_module, "chunk_policy_markdown", lambda _path: [])
    monkeypatch.setattr(api_module, "SentenceTransformerEmbedder", object)
    monkeypatch.setattr(
        api_module,
        "HybridRetriever",
        lambda *_args: SimpleNamespace(retrieve=lambda _query: []),
    )
    monkeypatch.setattr(
        api_module,
        "build_bank_registry",
        lambda: SimpleNamespace(http_client=SimpleNamespace(close=lambda: None)),
    )
    monkeypatch.setattr(api_module, "postgres_checkpointer", create_saver)
    monkeypatch.setattr(
        api_module,
        "build_graph",
        lambda *_args, checkpointer, **_kwargs: SimpleNamespace(checkpointer=checkpointer),
    )
    client = TestClient(create_app())

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _index: client.get("/disputes"), range(2)))

    assert [response.status_code for response in responses] == [200, 200]
    assert setup_calls == 1
