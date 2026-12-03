
import json

import pytest

from supervision_examples.evidence import (
    EvidenceError,
    EvidenceRecorder,
)
from supervision_examples.models import (
    ActionType,
    HumanDecision,
    HumanDecisionType,
    ImpactLevel,
    RequestStatus,
    SupervisionRequest,
    SupervisionResult,
)


def make_request(request_id="EVIDENCE-001"):
    return SupervisionRequest(
        request_id=request_id,
        action=ActionType.CUSTOMER_REFUND,
        impact=ImpactLevel.MEDIUM,
        reversible=True,
        confidence=0.95,
        requester_id="synthetic-requester",
        subject_ref="synthetic-subject",
        payload={
            "amount": 250,
            "currency": "INR",
            "description": "Synthetic test refund",
        },
    )


def make_result(request_id="EVIDENCE-001"):
    return SupervisionResult(
        request_id=request_id,
        status=RequestStatus.EXECUTED,
        route="sampled_review",
        reason="Approved by authorized reviewer",
        executed=True,
        side_effect_count=1,
        reviewer_id="reviewer-001",
    )


def make_decision(request_id="EVIDENCE-001"):
    request = make_request(request_id)

    return HumanDecision(
        request_id=request_id,
        request_fingerprint=request.fingerprint,
        reviewer_id="reviewer-001",
        decision=HumanDecisionType.APPROVE,
        reason="Synthetic evidence verified",
    )


def test_recorder_creates_evidence_directories(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")

    assert recorder.traces_dir.is_dir()
    assert recorder.snapshots_dir.is_dir()


def test_record_event_appends_valid_jsonl(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")
    request = make_request()
    result = make_result()

    recorder.record_event(
        "request_completed",
        request,
        result=result,
    )

    lines = recorder.trace_file.read_text(
        encoding="utf-8"
    ).splitlines()

    assert len(lines) == 1

    event = json.loads(lines[0])

    assert event["event_type"] == "request_completed"
    assert event["request_id"] == request.request_id
    assert event["result"]["status"] == "executed"


def test_multiple_events_are_appended(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")
    request = make_request()

    recorder.record_event("request_received", request)
    recorder.record_event("request_reviewed", request)

    lines = recorder.trace_file.read_text(
        encoding="utf-8"
    ).splitlines()

    assert len(lines) == 2


def test_event_contains_request_fingerprint(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")
    request = make_request()

    event = recorder.record_event(
        "request_received",
        request,
    )

    assert event["request_fingerprint"] == request.fingerprint


def test_event_records_human_decision(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")
    request = make_request()
    decision = make_decision()

    event = recorder.record_event(
        "human_decision",
        request,
        decision=decision,
    )

    assert event["human_decision"]["decision"] == "approve"
    assert event["human_decision"]["reviewer_id"] == "reviewer-001"


def test_payload_values_are_not_written_to_trace(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")

    request = SupervisionRequest(
        request_id="EVIDENCE-PRIVACY-001",
        action=ActionType.CUSTOMER_REFUND,
        impact=ImpactLevel.MEDIUM,
        reversible=True,
        confidence=0.95,
        requester_id="synthetic-requester",
        subject_ref="synthetic-subject",
        payload={
            "customer_email": "private@example.invalid",
            "account_reference": "PRIVATE-ACCOUNT-123",
            "amount": 999,
        },
    )

    recorder.record_event("request_received", request)

    contents = recorder.trace_file.read_text(encoding="utf-8")

    assert "private@example.invalid" not in contents
    assert "PRIVATE-ACCOUNT-123" not in contents
    assert '"amount"' not in contents


def test_snapshot_is_valid_json(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")
    request = make_request()
    result = make_result()

    snapshot_path = recorder.write_snapshot(request, result)

    snapshot = json.loads(
        snapshot_path.read_text(encoding="utf-8")
    )

    assert snapshot["request_id"] == request.request_id
    assert snapshot["result"]["status"] == "executed"


def test_snapshot_does_not_include_payload(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")

    request = SupervisionRequest(
        request_id="EVIDENCE-PRIVACY-002",
        action=ActionType.CUSTOMER_REFUND,
        impact=ImpactLevel.MEDIUM,
        reversible=True,
        confidence=0.95,
        requester_id="synthetic-requester",
        subject_ref="synthetic-subject",
        payload={"private_note": "DO-NOT-STORE-THIS"},
    )

    snapshot_path = recorder.write_snapshot(
        request,
        make_result(request.request_id),
    )

    contents = snapshot_path.read_text(encoding="utf-8")

    assert "DO-NOT-STORE-THIS" not in contents
    assert "private_note" not in contents


def test_snapshot_filename_is_sanitized(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")
    request_id = "EVIDENCE/SAFE:003"
    request = make_request(request_id)

    snapshot_path = recorder.write_snapshot(
        request,
        make_result(request_id),
    )

    assert snapshot_path.parent == recorder.snapshots_dir
    assert "/" not in snapshot_path.name
    assert ":" not in snapshot_path.name


def test_invalid_event_type_is_rejected(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")

    with pytest.raises(EvidenceError, match="event_type"):
        recorder.record_event("", make_request())


def test_invalid_request_is_rejected(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")

    with pytest.raises(EvidenceError, match="valid request"):
        recorder.record_event("request_received", object())


def test_invalid_result_is_rejected(tmp_path):
    recorder = EvidenceRecorder(tmp_path / "evidence")

    with pytest.raises(EvidenceError, match="Invalid supervision result"):
        recorder.record_event(
            "request_completed",
            make_request(),
            result=object(),
        )
