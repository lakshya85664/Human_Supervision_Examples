
import pytest

from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    HumanDecision,
    HumanDecisionType,
    RequestStatus,
    SupervisionRequest,
)
from supervision_examples.executor import (
    ActionExecutor,
    ExecutionNotAuthorizedError,
    DuplicateExecutionError,
    RequestConflictError,
)


@pytest.fixture
def executor():
    return ActionExecutor()


@pytest.fixture
def password_request():
    return SupervisionRequest(
        "EXEC-001",
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
        0.95,
        "agent-001",
        "synthetic-user-001",
        {"reset_method": "verified_email_link"},
    )


@pytest.fixture
def refund_request():
    return SupervisionRequest(
        "EXEC-002",
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
        0.95,
        "agent-001",
        "synthetic-customer-002",
        {"amount": 500, "currency": "INR"},
    )


@pytest.fixture
def account_request():
    return SupervisionRequest(
        "EXEC-003",
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
        0.95,
        "agent-001",
        "synthetic-customer-003",
        {"closure_reason": "Synthetic request"},
    )


def make_approval(request):
    return HumanDecision(
        request_id=request.request_id,
        request_fingerprint=request.fingerprint,
        reviewer_id="reviewer-001",
        decision=HumanDecisionType.APPROVE,
        reason="Synthetic evidence verified",
    )


def test_policy_allowed_password_reset_executes(
    executor, password_request
):
    receipt = executor.execute(
        password_request,
        RequestStatus.POLICY_ALLOWED,
    )

    assert receipt.status == RequestStatus.EXECUTED
    assert receipt.side_effect_count == 1
    assert receipt.simulated_effect == "SIMULATED_PASSWORD_RESET_LINK_CREATED"
    assert executor.execution_count == 1


def test_policy_allowed_refund_executes(
    executor, refund_request
):
    receipt = executor.execute(
        refund_request,
        RequestStatus.POLICY_ALLOWED,
    )

    assert receipt.status == RequestStatus.EXECUTED
    assert receipt.side_effect_count == 1


def test_account_closure_cannot_use_policy_permission(
    executor, account_request
):
    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            account_request,
            RequestStatus.POLICY_ALLOWED,
        )

    assert executor.execution_count == 0


def test_account_closure_executes_after_human_approval(
    executor, account_request
):
    approval = make_approval(account_request)

    receipt = executor.execute(
        account_request,
        RequestStatus.APPROVED,
        approved_fingerprint=account_request.fingerprint,
        human_decision=approval,
    )

    assert receipt.status == RequestStatus.EXECUTED
    assert receipt.action == "account_closure"
    assert executor.execution_count == 1


def test_pending_request_cannot_execute(executor, password_request):
    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            password_request,
            RequestStatus.PENDING_REVIEW,
        )

    assert executor.execution_count == 0


def test_rejected_request_cannot_execute(executor, password_request):
    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            password_request,
            RequestStatus.REJECTED,
        )

    assert executor.execution_count == 0


def test_approved_request_requires_human_decision(
    executor, account_request
):
    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            account_request,
            RequestStatus.APPROVED,
            approved_fingerprint=account_request.fingerprint,
        )

    assert executor.execution_count == 0


def test_wrong_approval_fingerprint_is_rejected(
    executor, account_request
):
    approval = make_approval(account_request)

    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            account_request,
            RequestStatus.APPROVED,
            approved_fingerprint="wrong-fingerprint",
            human_decision=approval,
        )

    assert executor.execution_count == 0


def test_approval_for_another_request_is_rejected(
    executor, account_request
):
    approval = HumanDecision(
        request_id="OTHER-REQUEST",
        request_fingerprint=account_request.fingerprint,
        reviewer_id="reviewer-001",
        decision=HumanDecisionType.APPROVE,
        reason="Wrong request",
    )

    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            account_request,
            RequestStatus.APPROVED,
            approved_fingerprint=account_request.fingerprint,
            human_decision=approval,
        )

    assert executor.execution_count == 0


def test_duplicate_execution_is_blocked(executor, password_request):
    executor.execute(
        password_request,
        RequestStatus.POLICY_ALLOWED,
    )

    with pytest.raises(DuplicateExecutionError):
        executor.execute(
            password_request,
            RequestStatus.POLICY_ALLOWED,
        )

    assert executor.execution_count == 1


def test_changed_payload_with_same_request_id_is_blocked(
    executor, password_request
):
    executor.execute(
        password_request,
        RequestStatus.POLICY_ALLOWED,
    )

    changed = SupervisionRequest(
        password_request.request_id,
        password_request.action,
        password_request.impact,
        password_request.reversible,
        password_request.confidence,
        password_request.requester_id,
        password_request.subject_ref,
        {"reset_method": "different_method"},
    )

    with pytest.raises(RequestConflictError):
        executor.execute(
            changed,
            RequestStatus.POLICY_ALLOWED,
        )

    assert executor.execution_count == 1


def test_self_approval_is_rejected_by_executor(
    executor, account_request
):
    approval = HumanDecision(
        request_id=account_request.request_id,
        request_fingerprint=account_request.fingerprint,
        reviewer_id=account_request.requester_id,
        decision=HumanDecisionType.APPROVE,
        reason="Self approval attempt",
    )

    with pytest.raises(ExecutionNotAuthorizedError):
        executor.execute(
            account_request,
            RequestStatus.APPROVED,
            approved_fingerprint=account_request.fingerprint,
            human_decision=approval,
        )

    assert executor.execution_count == 0
