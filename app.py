from datetime import datetime, timezone
from uuid import uuid4

import streamlit as st

from supervision_examples.models import (
    ActionType, HumanDecisionType, ImpactLevel, RequestStatus, SupervisionRequest
)
from supervision_examples.workflow import SupervisionWorkflow

st.set_page_config(page_title="Human Supervision Demo", page_icon="🛡️")
st.title("🛡️ Human Supervision in Code")
st.caption("Risk-based routing, human approval, and controlled action execution")
st.info("Demo only: actions are simulated. No real accounts or payments are changed.")

REVIEWER = "reviewer-demo-01"

@st.cache_resource
def get_workflow():
    return SupervisionWorkflow(
        policy_path="policies/risk_routes.yaml",
        authorized_reviewers={REVIEWER},
        sample_rate=1.0,
        timeout_seconds=300,
        evidence_dir="evidence",
    )

workflow = get_workflow()

st.header("1. Submit a sample request")
choices = {
    "Password reset — low impact": (ActionType.PASSWORD_RESET, ImpactLevel.LOW, True, {"channel": "email"}),
    "Customer refund — medium impact": (ActionType.CUSTOMER_REFUND, ImpactLevel.MEDIUM, True, {"amount": 50.0, "currency": "USD"}),
    "Account closure — high impact": (ActionType.ACCOUNT_CLOSURE, ImpactLevel.HIGH, False, {"reason": "Demo request"}),
}

with st.form("request_form"):
    action_label = st.selectbox("Action", list(choices))
    confidence = st.slider("AI confidence", 0.0, 1.0, 0.95, 0.01)
    requester = st.text_input("Requester ID", "customer-demo-001")
    create = st.form_submit_button("Submit request", type="primary")

if create:
    action, impact, reversible, payload = choices[action_label]
    request_id = "DEMO-" + uuid4().hex[:10].upper()
    try:
        req = SupervisionRequest(
            request_id=request_id,
            action=action,
            impact=impact,
            reversible=reversible,
            confidence=confidence,
            requester_id=requester.strip() or "customer-demo-001",
            subject_ref="demo-customer-001",
            payload=payload,
            created_at=datetime.now(timezone.utc),
        )
        result = workflow.process(req)
        st.session_state["last_request_id"] = request_id
        st.success(f"Created {request_id}")
        st.write(f"**Status:** {result.status.value}")
        st.write(f"**Route:** {result.route}")
        st.write(f"**Reason:** {result.reason}")
        if result.executed:
            st.success("Simulated action executed.")
        else:
            st.warning("Waiting for human review.")
    except Exception as exc:
        st.error(f"Request failed: {exc}")

st.divider()
st.header("2. Human review")

pending = [
    rid for rid, result in workflow.results.items()
    if result.status == RequestStatus.PENDING_REVIEW
]

if not pending:
    st.write("No requests are currently awaiting review.")
else:
    rid = st.selectbox("Pending request", pending)
    req = workflow.requests[rid]
    result = workflow.get_status(rid)
    st.write(f"**Action:** {req.action.value}")
    st.write(f"**Impact:** {req.impact.value}")
    st.write(f"**Confidence:** {req.confidence:.2f}")
    st.write(f"**Route:** {result.route}")
    st.write(f"**Reviewer:** {REVIEWER} (authorized demo reviewer)")

    with st.form("review_form"):
        decision_label = st.radio("Decision", ["Approve", "Reject"], horizontal=True)
        reason = st.text_input("Reason", "Reviewed in the demo interface")
        decide = st.form_submit_button("Submit decision")

    if decide:
        decision = HumanDecisionType.APPROVE if decision_label == "Approve" else HumanDecisionType.REJECT
        try:
            final_result = workflow.submit_review(
                request_id=rid,
                reviewer_id=REVIEWER,
                decision=decision,
                reason=reason,
                request_fingerprint=req.fingerprint,
            )
            st.success(f"Decision recorded: {final_result.status.value}")
            st.write(f"**Executed:** {final_result.executed}")
            st.rerun()
        except Exception as exc:
            st.error(f"Review failed: {exc}")

st.divider()
st.header("3. Workflow results")
if workflow.results:
    for rid, result in reversed(list(workflow.results.items())):
        with st.expander(f"{rid} — {result.status.value}"):
            st.write(f"Route: {result.route}")
            st.write(f"Executed: {result.executed}")
            st.write(f"Reason: {result.reason}")
else:
    st.write("Submit a request to see its result.")

st.caption("Demo uses in-memory state and local evidence files. Restarting the app clears pending requests. Do not enter real personal data.")
