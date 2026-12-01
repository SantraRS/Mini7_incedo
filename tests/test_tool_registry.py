"""Typed tool validation and permission enforcement tests."""

import httpx
import pytest
from pydantic import BaseModel

from app.tools.registry import (
    ToolDefinition,
    ToolPermission,
    ToolRegistry,
    build_bank_registry,
)


class LookupInput(BaseModel):
    customer_id: str


def test_registry_validates_inputs_and_wraps_results() -> None:
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="lookup",
            permission=ToolPermission.READ_ONLY,
            input_model=LookupInput,
            handler=lambda model, _: {"customer_id": model.customer_id},
        )
    )

    result = registry.invoke("lookup", {"customer_id": "C-1"}, execution_node="execute")

    assert result.tool_name == "lookup"
    assert result.result_id.startswith("tool-")
    assert result.data == {"customer_id": "C-1"}
    with pytest.raises(ValueError, match="customer_id"):
        registry.invoke("lookup", {}, execution_node="execute")


def test_side_effect_requires_act_node_and_idempotency_key() -> None:
    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="write",
            permission=ToolPermission.SIDE_EFFECT,
            input_model=LookupInput,
            handler=lambda model, key: {"key": key},
        )
    )

    with pytest.raises(PermissionError, match="act node"):
        registry.invoke(
            "write",
            {"customer_id": "C-1"},
            execution_node="execute",
            idempotency_key="request-1-refund",
        )
    with pytest.raises(ValueError, match="idempotency key"):
        registry.invoke(
            "write",
            {"customer_id": "C-1"},
            execution_node="act",
        )


def test_unknown_tools_are_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown tool"):
        ToolRegistry().invoke("not_registered", {}, execution_node="execute")


def test_bank_registry_retries_transient_http_failure() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        status = 503 if attempts == 1 else 200
        return httpx.Response(
            status,
            json={"customer_id": "C-1"},
            request=request,
        )

    client = httpx.Client(
        base_url="http://bank.test", transport=httpx.MockTransport(handler)
    )
    try:
        result = build_bank_registry(client).invoke(
            "get_customer", {"customer_id": "C-1"}, execution_node="execute"
        )
    finally:
        client.close()

    assert attempts == 2
    assert result.data == {"customer_id": "C-1"}
