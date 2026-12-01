"""Streamlit console for reviewing paused dispute cases."""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

API_URL = os.getenv("DISPUTE_API_URL", "http://localhost:8000").rstrip("/")


def api_get(path: str) -> Any:
    response = httpx.get(f"{API_URL}{path}", timeout=60)
    response.raise_for_status()
    return response.json()


def api_post(path: str, body: dict[str, Any]) -> Any:
    response = httpx.post(f"{API_URL}{path}", json=body, timeout=180)
    response.raise_for_status()
    return response.json()


def show_case(case: dict[str, Any]) -> None:
    dispute_id = case["dispute_id"]
    st.subheader(f"Dispute {dispute_id}")
    st.caption(f"Status: {case['status']} · Trace: {case.get('trace_id') or 'unknown'}")

    decision = case.get("decision")
    if decision:
        st.markdown("**Proposed decision**")
        st.write(f"Outcome: {decision['outcome']}")
        st.write(f"Proposed refund: ₹{decision['refund_amount']:,.2f}")
        st.write(decision["rationale"])
        st.write(f"Citations: {', '.join(decision.get('citations', [])) or 'None'}")
    else:
        st.info("The agent has not produced a proposed decision yet.")

    if case.get("approval_reasons"):
        st.markdown("**Why review is required**")
        for reason in case["approval_reasons"]:
            st.write(f"- {reason}")
    if case.get("status") == "escalated":
        message = case.get("escalation_message", "LLM output failed validation.")
        st.error(f"Human handling required: {message}")

    verification = case.get("verification")
    if verification:
        with st.expander("Verifier checks", expanded=True):
            for check in verification.get("checks", []):
                icon = "✅" if check["passed"] else "❌"
                st.write(f"{icon} **{check['name']}** — {check['details']}")

    with st.expander("Retrieved policy text", expanded=True):
        chunks = case.get("policy_chunks", [])
        if not chunks:
            st.write("No policy clauses were retrieved.")
        for chunk in chunks:
            st.markdown(f"**{chunk.get('chunk_id', 'Unknown clause')} — {chunk.get('title', '')}**")
            st.write(chunk.get("text", ""))

    with st.expander("Bank evidence", expanded=True):
        results = case.get("tool_results", [])
        if not results:
            st.write("No bank tool results are available.")
        for result in results:
            st.markdown(
                f"**{result.get('tool_name', 'Tool result')}** · "
                f"ID: {result.get('result_id', 'unknown')}"
            )
            st.json(result.get("data", result))

    if case["status"] != "pending":
        return

    with st.form(f"review-{dispute_id}"):
        action = st.radio("Review action", ["approve", "edit", "reject"], horizontal=True)
        edited_amount: float | None = None
        edited_rationale: str | None = None
        if action == "edit":
            if decision is None:
                st.warning("This case has no decision to edit yet.")
            else:
                edited_amount = st.number_input(
                    "Refund amount (₹)",
                    min_value=0.0,
                    value=float(decision["refund_amount"]),
                    step=100.0,
                )
                edited_rationale = st.text_area(
                    "Rationale", value=decision["rationale"], max_chars=2_000
                )
        submitted = st.form_submit_button("Submit review", type="primary")
    if submitted:
        payload: dict[str, Any] = {"action": action}
        if action == "edit" and decision is not None:
            edited = dict(decision)
            edited["refund_amount"] = edited_amount
            edited["rationale"] = edited_rationale
            payload["decision"] = edited
        try:
            updated = api_post(f"/disputes/{dispute_id}/review", payload)
            st.success(f"Review saved: {updated['status']}")
            st.rerun()
        except httpx.HTTPError as exc:
            st.error(f"Could not submit review: {exc}")


st.set_page_config(page_title="Dispute approvals", page_icon="🏦", layout="wide")
st.title("Dispute approval console")
st.caption(f"API: {API_URL}")

if st.button("Refresh cases"):
    st.rerun()

try:
    cases = api_get("/disputes")
except httpx.HTTPError as exc:
    st.error(f"Could not load pending disputes: {exc}")
    st.stop()

if not cases:
    st.info("There are no disputes waiting for review.")
else:
    tabs = st.tabs([case["dispute_id"][:8] for case in cases])
    for tab, case in zip(tabs, cases, strict=True):
        with tab:
            show_case(case)
