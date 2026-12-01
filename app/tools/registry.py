"""Typed bank tool registry with explicit read and side-effect permissions."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import Any
from uuid import uuid4

import httpx
from pydantic import BaseModel, ConfigDict

from app.config import get_settings
from app.tools.resilience import ResilientHTTPClient


class ToolPermission(StrEnum):
    """Permission category assigned to each registered tool."""

    READ_ONLY = "read_only"
    SIDE_EFFECT = "side_effect"


class CustomerInput(BaseModel):
    customer_id: str


class TransactionsInput(CustomerInput):
    from_date: str | None = None
    to_date: str | None = None


class RefundInput(BaseModel):
    customer_id: str
    transaction_id: str
    amount: float
    currency: str = "INR"
    reason: str


class TicketInput(BaseModel):
    customer_id: str
    subject: str
    description: str


class EmailInput(BaseModel):
    customer_id: str
    recipient: str
    subject: str
    body: str


class ToolResult(BaseModel):
    """Result envelope with a citation ID for downstream decisions."""

    result_id: str
    tool_name: str
    data: Any


ToolHandler = Callable[[BaseModel, str | None], Any]


class ToolDefinition(BaseModel):
    """Metadata for a typed tool and its implementation."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    name: str
    permission: ToolPermission
    input_model: type[BaseModel]
    handler: ToolHandler


class ToolRegistry:
    """Validate arguments and enforce execution context before calling a tool."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if definition.name in self._tools:
            raise ValueError(f"Tool already registered: {definition.name}")
        self._tools[definition.name] = definition

    def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        execution_node: str,
        idempotency_key: str | None = None,
    ) -> ToolResult:
        """Validate and invoke a tool, restricting writes to the act node."""
        try:
            tool = self._tools[name]
        except KeyError as exc:
            raise ValueError(f"Unknown tool: {name}") from exc
        if tool.permission is ToolPermission.SIDE_EFFECT:
            if execution_node != "act":
                raise PermissionError("Side-effect tools may only run from the act node")
            if not idempotency_key or not idempotency_key.strip():
                raise ValueError("Side-effect tools require an idempotency key")
        validated = tool.input_model.model_validate(arguments)
        result = tool.handler(validated, idempotency_key)
        return ToolResult(
            result_id=f"tool-{uuid4().hex}", tool_name=name, data=result
        )


def build_bank_registry(client: httpx.Client | None = None) -> ToolRegistry:
    """Register the mock bank API endpoints with typed inputs and permissions."""
    settings = get_settings()
    owns_client = client is None
    http = client or httpx.Client(base_url=settings.mock_bank_api_url, timeout=10.0)
    resilient = ResilientHTTPClient(http)
    registry = ToolRegistry()

    def get(path: str, params: dict[str, str] | None = None) -> Any:
        response = resilient.request("GET", path, params=params)
        response.raise_for_status()
        return response.json()

    def post(path: str) -> ToolHandler:
        def handler(model: BaseModel, key: str | None) -> Any:
            response = resilient.request(
                "POST",
                path,
                json=model.model_dump(),
                headers={"Idempotency-Key": key} if key else {},
            )
            response.raise_for_status()
            return response.json()

        return handler

    registry.register(
        ToolDefinition(
            name="get_customer",
            permission=ToolPermission.READ_ONLY,
            input_model=CustomerInput,
            handler=lambda model, _: get(f"/customers/{model.customer_id}"),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_transactions",
            permission=ToolPermission.READ_ONLY,
            input_model=TransactionsInput,
            handler=lambda model, _: get(
                f"/customers/{model.customer_id}/transactions",
                {
                    key: value
                    for key, value in {"from": model.from_date, "to": model.to_date}.items()
                    if value
                },
            ),
        )
    )
    registry.register(
        ToolDefinition(
            name="get_disputes",
            permission=ToolPermission.READ_ONLY,
            input_model=CustomerInput,
            handler=lambda model, _: get(f"/customers/{model.customer_id}/disputes"),
        )
    )
    for name, input_model, path in (
        ("issue_refund", RefundInput, "/refunds"),
        ("create_ticket", TicketInput, "/tickets"),
        ("send_email", EmailInput, "/emails"),
    ):
        registry.register(
            ToolDefinition(
                name=name,
                permission=ToolPermission.SIDE_EFFECT,
                input_model=input_model,
                handler=post(path),
            )
        )
    if owns_client:
        # Keep the underlying client available for the registry lifetime.
        registry.http_client = http
    registry.resilient_client = resilient
    return registry
