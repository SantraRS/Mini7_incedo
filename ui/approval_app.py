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


def submit_dispute(customer_id: str, message: str) -> Any:
    """Submit a customer dispute after trimming and validating the form fields."""
    normalized_customer_id = customer_id.strip()
    normalized_message = message.strip()
    if not normalized_customer_id:
        raise ValueError("Enter a customer ID.")
    if not normalized_message:
        raise ValueError("Describe the disputed transaction.")
    return api_post(
        "/disputes",
        {"customer_id": normalized_customer_id, "message": normalized_message},
    )


def show_submission(result: dict[str, Any]) -> None:
    """Show the latest case submission and its next step."""
    st.markdown("### Latest submission")
    st.caption(f"Dispute ID: {result['dispute_id']}")
    st.write(f"Status: **{result['status']}**")
    if result.get("approval_reasons"):
        st.write("Review reasons: " + "; ".join(result["approval_reasons"]))
    decision = result.get("decision")
    if decision:
        st.write(f"Proposed outcome: **{decision['outcome']}**")
        if decision.get("refund_amount", 0) > 0:
            st.write(f"Proposed refund: ₹{decision['refund_amount']:,.2f}")
    if result["status"] == "pending":
        st.info("This case is waiting in the approval queue below.")
    elif result["status"] == "escalated":
        st.warning(result.get("escalation_message") or "A human needs to handle this case.")
    else:
        st.success("The agent finished processing this case.")


def show_case(case: dict[str, Any]) -> None:
    dispute_id = case["dispute_id"]
    with st.container(border=True):
        top = st.columns([3, 1])
        top[0].subheader(f"Dispute {dispute_id[:8]}")
        top[0].caption(f"Case ID: {dispute_id}")
        top[1].metric("Status", case["status"].replace("_", " ").title())

        decision = case.get("decision")
        if decision:
            summary = st.columns(3)
            summary[0].metric("Proposed outcome", decision["outcome"].replace("_", " ").title())
            summary[1].metric("Refund amount", f"₹{decision['refund_amount']:,.2f}")
            verification = case.get("verification") or {}
            tool_failed = any(result.get("error") for result in case.get("tool_results", []))
            summary[2].metric(
                "Evidence checks",
                "On hold"
                if tool_failed
                else f"{sum(check['passed'] for check in verification.get('checks', []))}/"
                f"{len(verification.get('checks', []))} passed",
            )
            st.write(decision["rationale"])
            st.caption(f"Cited evidence: {', '.join(decision.get('citations', [])) or 'None'}")
        else:
            st.info("The agent has not produced a proposed decision yet.")

        if case.get("approval_reasons"):
            st.markdown("**Why this needs your review**")
            for reason in case["approval_reasons"]:
                st.write(f"• {reason}")
        if any(result.get("error") for result in case.get("tool_results", [])):
            st.warning(
                "We couldn’t retrieve all the information needed. This case is on hold for "
                "a person to review, and no refund has been issued."
            )
        if case.get("status") == "escalated":
            message = case.get("escalation_message", "LLM output failed validation.")
            st.error(f"Human handling required: {message}")

        verification = case.get("verification")
        if verification:
            with st.expander("Evidence checks", expanded=False):
                for check in verification.get("checks", []):
                    icon = "✅" if check["passed"] else "❌"
                    st.write(f"{icon} **{check['name']}** — {check['details']}")

        with st.expander("Policy clauses", expanded=False):
            chunks = case.get("policy_chunks", [])
            if not chunks:
                st.write("No policy clauses were retrieved.")
            for chunk in chunks:
                st.markdown(
                    f"**{chunk.get('chunk_id', 'Unknown clause')} — {chunk.get('title', '')}**"
                )
                st.write(chunk.get("text", ""))

        with st.expander("Bank evidence and tool activity", expanded=False):
            results = case.get("tool_results", [])
            if not results:
                st.write("No bank tool results are available.")
            for result in results:
                st.markdown(
                    f"**{result.get('tool_name', 'Tool result')}** · "
                    f"ID: {result.get('result_id', 'unknown')}"
                )
                if result.get("error"):
                    st.warning(result["error"])
                else:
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


def render_app() -> None:
    """Render the dispute intake form and approval console."""
    st.set_page_config(page_title="Bank dispute care", page_icon="🏦", layout="wide")
    st.markdown(
        """
        <style>
        [data-testid="stAppViewContainer"] { background: #F4F7F5; }
        .block-container { max-width: 1120px; padding-top: 2.2rem; padding-bottom: 4rem; }
        [data-testid="stHeader"] { background: transparent; }
        #MainMenu, footer { visibility: hidden; }
        [data-testid="stDecoration"], [data-testid="stDeployButton"] { display: none; }
        h1, h2, h3 { color: #18322B; letter-spacing: -0.025em; }
        .hero {
            background: linear-gradient(120deg, #143B34 0%, #1E6858 100%);
            color: #F5FBF8; border-radius: 24px; padding: 2rem 2.2rem;
            margin: 0 0 1.6rem 0; box-shadow: 0 14px 36px rgba(23, 67, 57, .15);
        }
        .hero-kicker { color: #B7E4D4; text-transform: uppercase; letter-spacing: .12em;
            font-size: .76rem; font-weight: 700; margin-bottom: .6rem; }
        .hero-title { color: #FFFFFF; font-size: clamp(2rem, 4vw, 3rem);
            line-height: 1.08; font-weight: 750; margin: 0 0 .65rem 0; }
        .hero-copy { color: #DCEDE7; font-size: 1.03rem; max-width: 680px; margin: 0; }
        [data-testid="stForm"] { background: #FFFFFF; border: 1px solid #E1EAE5;
            border-radius: 18px; padding: 1.2rem 1.3rem; }
        [data-testid="stVerticalBlockBorderWrapper"] { border-radius: 18px; }
        div[data-testid="stButton"] > button[kind="primary"],
        div[data-testid="stFormSubmitButton"] > button[kind="primary"] {
            border-radius: 10px; font-weight: 650; min-height: 2.8rem;
        }
        [data-testid="stMetric"] { background: #F8FAF9; border: 1px solid #E6ECE8;
            border-radius: 12px; padding: .7rem .85rem; }
        [data-testid="stMetricValue"] { color: #205C4E; font-size: 1.4rem; }
        [data-testid="stExpander"] { border-color: #E2EAE5; border-radius: 12px; }
        .step-number { display:inline-grid; place-items:center; width:1.7rem; height:1.7rem;
            margin-right:.55rem; border-radius:50%; color:#1E6858; background:#E5F2EC;
            font-weight:700; }
        </style>
        <section class="hero">
          <div class="hero-kicker">Bank dispute care</div>
          <div class="hero-title">Let’s make this right.</div>
          <p class="hero-copy">Tell us what happened. We’ll check the transaction and policy,
          then show you the next step clearly.</p>
        </section>
        """,
        unsafe_allow_html=True,
    )

    intake_col, guide_col = st.columns([1.3, 0.7], gap="large")
    with intake_col:
        st.markdown("### Start a dispute")
        st.caption("A few details help us find the right transaction.")
        with st.container(border=True):
            with st.form("new-dispute"):
                customer_id = st.text_input(
                    "Customer ID",
                    placeholder="For example, CUST-001",
                    help="Use a demo customer ID such as CUST-001 through CUST-030.",
                )
                message = st.text_area(
                    "Describe the problem",
                    placeholder=(
                        "Example: I was charged twice by Banyan Cafe for ₹849. Please investigate."
                    ),
                    height=125,
                )
                submitted = st.form_submit_button(
                    "Review my dispute →", type="primary", use_container_width=True
                )
            if submitted:
                try:
                    st.session_state["latest_submission"] = submit_dispute(
                        customer_id, message
                    )
                except ValueError as exc:
                    st.error(str(exc))
                except httpx.HTTPError as exc:
                    st.error(f"Could not submit dispute: {exc}")

    with guide_col:
        st.markdown("### What happens next")
        with st.container(border=True):
            st.markdown(
                "<span class='step-number'>1</span> **We check the details**\n\n"
                "Your request is matched against bank activity and policy clauses.\n\n"
                "<span class='step-number'>2</span> **We verify the evidence**\n\n"
                "The proposed decision is checked against transaction evidence.\n\n"
                "<span class='step-number'>3</span> **A person reviews when needed**\n\n"
                "Cases needing approval stay here until a reviewer decides.",
                unsafe_allow_html=True,
            )
        st.caption("Demo environment · synthetic bank data · no real refunds are issued")

    if latest_submission := st.session_state.get("latest_submission"):
        with st.container(border=True):
            show_submission(latest_submission)

    st.divider()
    queue_header = st.columns([3, 1])
    queue_header[0].markdown("## Your review queue")
    queue_header[0].caption(
        "Cases that need a human decision, with policy and bank evidence attached."
    )
    refresh = queue_header[1].button("↻ Refresh cases", use_container_width=True)
    if refresh:
        st.rerun()

    try:
        cases = api_get("/disputes")
    except httpx.HTTPError as exc:
        st.error(f"Could not load pending disputes: {exc}")
        st.stop()

    if not cases:
        with st.container(border=True):
            st.markdown("### You’re all caught up ✨")
            st.write(
                "No cases need review right now. New disputes that need a person will appear here."
            )
    else:
        st.caption(f"{len(cases)} case{'s' if len(cases) != 1 else ''} waiting for review")
        tabs = st.tabs([case["dispute_id"][:8] for case in cases])
        for tab, case in zip(tabs, cases, strict=True):
            with tab:
                show_case(case)


if __name__ == "__main__":
    render_app()
