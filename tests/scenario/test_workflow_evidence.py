
import json
from datetime import datetime, timedelta, timezone

import pytest

from supervision_examples.approval import DeterministicReviewerAdapter
from supervision_examples.models import (
    ActionType,
    HumanDecisionType,
    ImpactLevel,
    RequestStatus,
    SupervisionRequest,
)
from supervision_examples.workflow import SupervisionWorkflow


class FakeClock:
    def __init__(self):
        self.current = datetime(
            2026, 12, 3, 10, 0, tzinfo=timezone.utc
        )

    def __call__(self):
        return self.current

    def advance(self, seconds):
        self.current += timedelta(seconds=seconds)


@pytest.fixture
def evidence_workflow(tmp_path):
    clock = FakeClock()

    workflow = SupervisionWorkflow(
        policy_path="policies/risk_routes.yaml",
        authorized_reviewers={"reviewer-001"},
        sample_rate=1.0,
        timeout_seconds=300,
        clock=clock,
        evidence_dir=str(tmp_path / "evidence"),
    )

    return workflow, clock


def make_request(
    request_id,
    action=ActionType.CUSTOMER_REFUND,
    impact=ImpactLevel.MEDIUM,
    reversible=True,
    payload=None,
):
    return SupervisionRequest(
        request_id=request_id,
        action=action,
        impact=impact,
        reversible=reversible,
        confidence=0.95,
        requester_id="synthetic-requester",
        subject_ref=f"synthetic-{request_id}",
        payload=payload or {"scenario": "evidence-integration-test"},
    )


def read_events(workflow):
    path = workflow.evidence.trace_file

    if not path.exists():
        return []

    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_automatic_execution_creates_trace_and_snapshot(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request(
        "EVIDENCE-AUTO-001",
        action=ActionType.PASSWORD_RESET,
        impact=ImpactLevel.LOW,
    )

    result = workflow.process(request)

    events = read_events(workflow)
    snapshot_path = (
        workflow.evidence.snapshots_dir
        / "EVIDENCE-AUTO-001.json"
    )

    assert result.status == RequestStatus.EXECUTED
    assert len(events) == 1
    assert events[0]["event_type"] == "request_processed"
    assert events[0]["request_id"] == request.request_id
    assert snapshot_path.exists()


def test_pending_review_creates_review_requested_event(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request("EVIDENCE-PENDING-001")

    result = workflow.process(request)

    events = read_events(workflow)

    assert result.status == RequestStatus.PENDING_REVIEW
    assert len(events) == 1
    assert events[0]["event_type"] == "review_requested"
    assert events[0]["result"]["status"] == "pending_review"


def test_human_approval_is_recorded_in_trace_and_snapshot(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request("EVIDENCE-APPROVE-001")

    workflow.process(request)

    result = workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.APPROVE,
        "Synthetic evidence verified",
        request.fingerprint,
    )

    events = read_events(workflow)

    snapshot_path = (
        workflow.evidence.snapshots_dir
        / "EVIDENCE-APPROVE-001.json"
    )

    snapshot = json.loads(
        snapshot_path.read_text(encoding="utf-8")
    )

    assert result.status == RequestStatus.EXECUTED
    assert len(events) == 2
    assert events[1]["event_type"] == "human_approved"
    assert events[1]["human_decision"]["decision"] == "approve"
    assert events[1]["human_decision"]["reviewer_id"] == "reviewer-001"
    assert snapshot["result"]["status"] == "executed"
    assert snapshot["human_decision"]["decision"] == "approve"


def test_human_rejection_is_recorded_without_execution(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request("EVIDENCE-REJECT-001")

    workflow.process(request)

    result = workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.REJECT,
        "Synthetic evidence insufficient",
        request.fingerprint,
    )

    events = read_events(workflow)

    assert result.status == RequestStatus.REJECTED
    assert result.executed is False
    assert len(events) == 2
    assert events[1]["event_type"] == "human_rejected"
    assert events[1]["result"]["side_effect_count"] == 0
    assert events[1]["human_decision"]["decision"] == "reject"


def test_timeout_is_recorded_in_evidence(
    evidence_workflow,
):
    workflow, clock = evidence_workflow

    request = make_request(
        "EVIDENCE-TIMEOUT-001",
        action=ActionType.ACCOUNT_CLOSURE,
        impact=ImpactLevel.HIGH,
        reversible=False,
    )

    workflow.process(request)
    clock.advance(301)

    expired = workflow.expire_pending()

    events = read_events(workflow)

    assert expired == [request.request_id]
    assert events[-1]["event_type"] == "review_expired"
    assert events[-1]["result"]["status"] == "expired"


def test_adapter_approval_is_recorded_once(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request(
        "EVIDENCE-ADAPTER-001",
        action=ActionType.ACCOUNT_CLOSURE,
        impact=ImpactLevel.HIGH,
        reversible=False,
    )

    workflow.process(request)

    adapter = DeterministicReviewerAdapter(
        decisions={
            request.request_id: {
                "reviewer_id": "reviewer-001",
                "decision": HumanDecisionType.APPROVE,
                "reason": "Synthetic adapter approval",
                "request_fingerprint": request.fingerprint,
            }
        }
    )

    result = workflow.apply_reviewer_adapter(
        request.request_id,
        adapter,
    )

    events = read_events(workflow)

    assert result.status == RequestStatus.EXECUTED
    assert len(events) == 2
    assert events[-1]["event_type"] == "human_approved"


def test_evidence_excludes_private_payload_values(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request(
        "EVIDENCE-PRIVACY-001",
        payload={
            "customer_email": "private@example.invalid",
            "account_reference": "PRIVATE-ACCOUNT-999",
            "amount": 500,
        },
    )

    workflow.process(request)

    trace_contents = workflow.evidence.trace_file.read_text(
        encoding="utf-8"
    )

    snapshot_path = (
        workflow.evidence.snapshots_dir
        / "EVIDENCE-PRIVACY-001.json"
    )

    snapshot_contents = snapshot_path.read_text(
        encoding="utf-8"
    )

    for secret in (
        "private@example.invalid",
        "PRIVATE-ACCOUNT-999",
        "PRIVATE-ACCOUNT-999",
    ):
        assert secret not in trace_contents
        assert secret not in snapshot_contents

    assert '"payload"' not in trace_contents
    assert '"payload"' not in snapshot_contents


def test_snapshot_matches_latest_workflow_result(
    evidence_workflow,
):
    workflow, _ = evidence_workflow

    request = make_request("EVIDENCE-SNAPSHOT-001")

    workflow.process(request)

    workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.APPROVE,
        "Synthetic approval",
        request.fingerprint,
    )

    snapshot_path = (
        workflow.evidence.snapshots_dir
        / "EVIDENCE-SNAPSHOT-001.json"
    )

    snapshot = json.loads(
        snapshot_path.read_text(encoding="utf-8")
    )

    latest_result = workflow.get_status(request.request_id)

    assert snapshot["request_id"] == request.request_id
    assert snapshot["result"]["status"] == latest_result.status.value
    assert snapshot["result"]["executed"] == latest_result.executed
    assert (
        snapshot["result"]["side_effect_count"]
        == latest_result.side_effect_count
    )
