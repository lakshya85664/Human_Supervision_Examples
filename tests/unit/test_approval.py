
import pytest
from datetime import datetime, timedelta, timezone

from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    HumanDecisionType,
    RequestStatus,
    SupervisionRequest,
)
from supervision_examples.approval import (
    ApprovalManager,
    DeterministicReviewerAdapter,
    ApprovalError,
    UnauthorizedReviewerError,
    SelfApprovalError,
    ApprovalExpiredError,
    DuplicateDecisionError,
    RequestBindingError,
)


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
def clock():
    return FakeClock()


@pytest.fixture
def refund_request():
    return SupervisionRequest(
        request_id="APP-001",
        action=ActionType.CUSTOMER_REFUND,
        impact=ImpactLevel.MEDIUM,
        reversible=True,
        confidence=0.90,
        requester_id="agent-001",
        subject_ref="synthetic-customer-001",
        payload={"amount": 500, "currency": "INR"},
    )


@pytest.fixture
def manager(clock):
    return ApprovalManager(
        authorized_reviewers={"reviewer-001", "agent-001"},
        timeout_seconds=300,
        clock=clock,
    )


def approve(manager, refund_request, reviewer="reviewer-001"):
    return manager.review(
        request_id=refund_request.request_id,
        reviewer_id=reviewer,
        decision=HumanDecisionType.APPROVE,
        reason="Synthetic evidence verified",
        request_fingerprint=refund_request.fingerprint,
    )


def test_submit_creates_pending_review(manager, refund_request):
    record = manager.submit(refund_request)

    assert record.status == RequestStatus.PENDING_REVIEW
    assert manager.get_status(refund_request.request_id) == RequestStatus.PENDING_REVIEW


def test_authorized_reviewer_can_approve(manager, refund_request):
    manager.submit(refund_request)

    result = approve(manager, refund_request)

    assert result.decision == HumanDecisionType.APPROVE
    assert result.request_fingerprint == refund_request.fingerprint
    assert manager.get_status(refund_request.request_id) == RequestStatus.APPROVED


def test_authorized_reviewer_can_reject(manager, refund_request):
    manager.submit(refund_request)

    result = manager.review(
        refund_request.request_id,
        "reviewer-001",
        HumanDecisionType.REJECT,
        "Synthetic evidence insufficient",
        refund_request.fingerprint,
    )

    assert result.decision == HumanDecisionType.REJECT
    assert manager.get_status(refund_request.request_id) == RequestStatus.REJECTED


def test_unauthorized_reviewer_is_denied(manager, refund_request):
    manager.submit(refund_request)

    with pytest.raises(UnauthorizedReviewerError):
        approve(manager, refund_request, reviewer="unknown-reviewer")

    assert manager.get_status(refund_request.request_id) == RequestStatus.PENDING_REVIEW


def test_requester_cannot_approve_own_request(manager, refund_request):
    manager.submit(refund_request)

    with pytest.raises(SelfApprovalError):
        approve(manager, refund_request, reviewer="agent-001")

    assert manager.get_status(refund_request.request_id) == RequestStatus.PENDING_REVIEW


def test_missing_response_does_not_approve(manager, refund_request):
    manager.submit(refund_request)

    adapter = DeterministicReviewerAdapter(decisions={})
    result = manager.apply_adapter(refund_request.request_id, adapter)

    assert result is None
    assert manager.get_status(refund_request.request_id) == RequestStatus.PENDING_REVIEW


def test_timeout_expires_pending_review(manager, refund_request, clock):
    manager.submit(refund_request)
    clock.advance(301)

    expired = manager.expire_pending()

    assert expired == [refund_request.request_id]
    assert manager.get_status(refund_request.request_id) == RequestStatus.EXPIRED


def test_expired_review_cannot_be_approved(manager, refund_request, clock):
    manager.submit(refund_request)
    clock.advance(301)

    with pytest.raises(ApprovalExpiredError):
        approve(manager, refund_request)

    assert manager.get_status(refund_request.request_id) == RequestStatus.EXPIRED


def test_duplicate_submission_is_rejected(manager, refund_request):
    manager.submit(refund_request)

    with pytest.raises(DuplicateDecisionError):
        manager.submit(refund_request)


def test_duplicate_decision_is_rejected(manager, refund_request):
    manager.submit(refund_request)
    approve(manager, refund_request)

    with pytest.raises(DuplicateDecisionError):
        approve(manager, refund_request)


def test_empty_review_reason_is_rejected(manager, refund_request):
    manager.submit(refund_request)

    with pytest.raises(ApprovalError):
        manager.review(
            refund_request.request_id,
            "reviewer-001",
            HumanDecisionType.APPROVE,
            "   ",
            refund_request.fingerprint,
        )


def test_wrong_fingerprint_is_rejected(manager, refund_request):
    manager.submit(refund_request)

    with pytest.raises(RequestBindingError):
        manager.review(
            refund_request.request_id,
            "reviewer-001",
            HumanDecisionType.APPROVE,
            "Evidence checked",
            "incorrect-fingerprint",
        )

    assert manager.get_status(refund_request.request_id) == RequestStatus.PENDING_REVIEW


def test_request_mutation_after_submission_is_detected(manager, refund_request):
    manager.submit(refund_request)

    refund_request.payload["amount"] = 9999

    with pytest.raises(RequestBindingError):
        approve(manager, refund_request)


def test_adapter_can_submit_deterministic_approval(manager, refund_request):
    manager.submit(refund_request)

    adapter = DeterministicReviewerAdapter(
        decisions={
            refund_request.request_id: {
                "reviewer_id": "reviewer-001",
                "decision": HumanDecisionType.APPROVE,
                "reason": "Deterministic test approval",
                "request_fingerprint": refund_request.fingerprint,
            }
        }
    )

    result = manager.apply_adapter(refund_request.request_id, adapter)

    assert result is not None
    assert result.decision == HumanDecisionType.APPROVE
    assert manager.get_status(refund_request.request_id) == RequestStatus.APPROVED


def test_invalid_decision_is_rejected(manager, refund_request):
    manager.submit(refund_request)

    with pytest.raises(ApprovalError):
        manager.review(
            refund_request.request_id,
            "reviewer-001",
            "approve",
            "Invalid decision type",
            refund_request.fingerprint,
        )
