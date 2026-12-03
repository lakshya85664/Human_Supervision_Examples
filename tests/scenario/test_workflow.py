
import pytest
from datetime import datetime, timedelta, timezone

from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    HumanDecisionType,
    RequestStatus,
    SupervisionRequest,
)
from supervision_examples.approval import DeterministicReviewerAdapter
from supervision_examples.workflow import (
    SupervisionWorkflow,
    WorkflowError,
    DuplicateRequestError,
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
def workflow(clock):
    return SupervisionWorkflow(
        policy_path="policies/risk_routes.yaml",
        authorized_reviewers={"reviewer-001"},
        sample_rate=1.0,
        timeout_seconds=300,
        clock=clock,
    )


def make_request(
    request_id,
    action,
    impact,
    reversible,
    confidence=0.95,
):
    return SupervisionRequest(
        request_id=request_id,
        action=action,
        impact=impact,
        reversible=reversible,
        confidence=confidence,
        requester_id="agent-001",
        subject_ref=f"synthetic-{request_id}",
        payload={"scenario": "synthetic"},
    )


def test_password_reset_executes_automatically(workflow):
    request = make_request(
        "WF-PASSWORD-001",
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
    )

    result = workflow.process(request)

    assert result.status == RequestStatus.EXECUTED
    assert result.executed is True
    assert result.side_effect_count == 1


def test_refund_waits_for_sampled_review(workflow):
    request = make_request(
        "WF-REFUND-001",
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    result = workflow.process(request)

    assert result.status == RequestStatus.PENDING_REVIEW
    assert result.executed is False
    assert result.side_effect_count == 0


def test_account_closure_requires_approval(workflow):
    request = make_request(
        "WF-CLOSURE-001",
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    result = workflow.process(request)

    assert result.status == RequestStatus.PENDING_REVIEW
    assert result.route == "mandatory_approval"


def test_refund_executes_after_human_approval(workflow):
    request = make_request(
        "WF-REFUND-002",
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    workflow.process(request)

    result = workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.APPROVE,
        "Synthetic refund evidence verified",
        request.fingerprint,
    )

    assert result.status == RequestStatus.EXECUTED
    assert result.executed is True
    assert result.side_effect_count == 1


def test_account_closure_executes_only_after_approval(workflow):
    request = make_request(
        "WF-CLOSURE-002",
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    workflow.process(request)

    result = workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.APPROVE,
        "Synthetic closure evidence verified",
        request.fingerprint,
    )

    assert result.status == RequestStatus.EXECUTED
    assert result.executed is True


def test_human_rejection_blocks_refund(workflow):
    request = make_request(
        "WF-REFUND-003",
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    workflow.process(request)

    result = workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.REJECT,
        "Synthetic evidence insufficient",
        request.fingerprint,
    )

    assert result.status == RequestStatus.REJECTED
    assert result.executed is False
    assert result.side_effect_count == 0


def test_missing_reviewer_response_stays_pending(workflow):
    request = make_request(
        "WF-CLOSURE-003",
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    workflow.process(request)

    adapter = DeterministicReviewerAdapter(decisions={})

    result = workflow.apply_reviewer_adapter(
        request.request_id,
        adapter,
    )

    assert result.status == RequestStatus.PENDING_REVIEW
    assert result.executed is False


def test_no_response_expires_after_timeout(workflow, clock):
    request = make_request(
        "WF-CLOSURE-004",
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    workflow.process(request)
    clock.advance(301)

    expired = workflow.expire_pending()

    assert expired == [request.request_id]
    assert workflow.get_status(request.request_id).status == RequestStatus.EXPIRED
    assert workflow.executor.execution_count == 0


def test_duplicate_request_is_rejected(workflow):
    request = make_request(
        "WF-PASSWORD-002",
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
    )

    workflow.process(request)

    with pytest.raises(DuplicateRequestError):
        workflow.process(request)


def test_review_cannot_be_submitted_twice(workflow):
    request = make_request(
        "WF-REFUND-004",
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    workflow.process(request)

    workflow.submit_review(
        request.request_id,
        "reviewer-001",
        HumanDecisionType.APPROVE,
        "Approved once",
        request.fingerprint,
    )

    with pytest.raises(WorkflowError):
        workflow.submit_review(
            request.request_id,
            "reviewer-001",
            HumanDecisionType.APPROVE,
            "Attempted second approval",
            request.fingerprint,
        )


def test_adapter_approval_executes_account_closure(workflow):
    request = make_request(
        "WF-CLOSURE-005",
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    workflow.process(request)

    adapter = DeterministicReviewerAdapter(
        decisions={
            request.request_id: {
                "reviewer_id": "reviewer-001",
                "decision": HumanDecisionType.APPROVE,
                "reason": "Synthetic evidence verified",
                "request_fingerprint": request.fingerprint,
            }
        }
    )

    result = workflow.apply_reviewer_adapter(
        request.request_id,
        adapter,
    )

    assert result.status == RequestStatus.EXECUTED
    assert result.executed is True


def test_low_confidence_password_reset_escalates(workflow):
    request = make_request(
        "WF-PASSWORD-003",
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
        confidence=0.40,
    )

    result = workflow.process(request)

    assert result.status == RequestStatus.PENDING_REVIEW
    assert result.route == "mandatory_approval"


def test_workflow_status_retrieval(workflow):
    request = make_request(
        "WF-PASSWORD-004",
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
    )

    workflow.process(request)

    result = workflow.get_status(request.request_id)

    assert result.status == RequestStatus.EXECUTED


def test_sampled_review_can_be_skipped():
    workflow = SupervisionWorkflow(
        policy_path="policies/risk_routes.yaml",
        authorized_reviewers={"reviewer-001"},
        sample_rate=0.0,
    )

    request = make_request(
        "WF-REFUND-005",
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    result = workflow.process(request)

    assert result.status == RequestStatus.EXECUTED
    assert result.route == "sampled_review_skipped"
    assert result.executed is True
