
import pytest
from dataclasses import FrozenInstanceError
from datetime import datetime

from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    RequestStatus,
    HumanDecisionType,
    SupervisionRequest,
    HumanDecision,
    SupervisionResult,
)


@pytest.fixture
def valid_request():
    return SupervisionRequest(
        request_id="CASE-001",
        action=ActionType.PASSWORD_RESET,
        impact=ImpactLevel.LOW,
        reversible=True,
        confidence=0.95,
        requester_id="agent-001",
        subject_ref="synthetic-user-001",
        payload={"reset_method": "email_link"},
    )


def test_valid_request_is_created(valid_request):
    assert valid_request.request_id == "CASE-001"
    assert valid_request.action == ActionType.PASSWORD_RESET
    assert valid_request.confidence == 0.95


def test_request_created_at_is_timezone_aware(valid_request):
    assert valid_request.created_at.tzinfo is not None
    assert valid_request.created_at.utcoffset() is not None


def test_request_fingerprint_is_stable(valid_request):
    assert valid_request.fingerprint == valid_request.fingerprint
    assert len(valid_request.fingerprint) == 64


def test_fingerprint_changes_when_payload_changes(valid_request):
    changed = SupervisionRequest(
        request_id="CASE-001",
        action=ActionType.PASSWORD_RESET,
        impact=ImpactLevel.LOW,
        reversible=True,
        confidence=0.95,
        requester_id="agent-001",
        subject_ref="synthetic-user-001",
        payload={"reset_method": "verified_support"},
    )

    assert changed.fingerprint != valid_request.fingerprint


@pytest.mark.parametrize("confidence", [-0.1, 1.1, float("nan"), float("inf"), True])
def test_invalid_confidence_is_rejected(confidence):
    with pytest.raises(ValueError):
        SupervisionRequest(
            "CASE-002",
            ActionType.PASSWORD_RESET,
            ImpactLevel.LOW,
            True,
            confidence,
            "agent-001",
            "synthetic-user-002",
            {},
        )


def test_invalid_action_type_is_rejected():
    with pytest.raises(ValueError):
        SupervisionRequest(
            "CASE-003",
            "password_reset",
            ImpactLevel.LOW,
            True,
            0.9,
            "agent-001",
            "synthetic-user-003",
            {},
        )


def test_empty_request_id_is_rejected():
    with pytest.raises(ValueError):
        SupervisionRequest(
            "",
            ActionType.PASSWORD_RESET,
            ImpactLevel.LOW,
            True,
            0.9,
            "agent-001",
            "synthetic-user-004",
            {},
        )


def test_naive_datetime_is_rejected():
    with pytest.raises(ValueError):
        SupervisionRequest(
            "CASE-005",
            ActionType.PASSWORD_RESET,
            ImpactLevel.LOW,
            True,
            0.9,
            "agent-001",
            "synthetic-user-005",
            {},
            created_at=datetime(2026, 12, 3, 10, 0),
        )


@pytest.mark.parametrize(
    "secret_key",
    [
        "password",
        "new_password",
        "temporary_password",
        "api_key",
        "access_token",
        "credentials",
    ],
)
def test_secret_fields_are_rejected(secret_key):
    with pytest.raises(ValueError):
        SupervisionRequest(
            "CASE-006",
            ActionType.PASSWORD_RESET,
            ImpactLevel.LOW,
            True,
            0.9,
            "agent-001",
            "synthetic-user-006",
            {secret_key: "synthetic-secret-value"},
        )


def test_human_decision_requires_reason(valid_request):
    with pytest.raises(ValueError):
        HumanDecision(
            request_id=valid_request.request_id,
            request_fingerprint=valid_request.fingerprint,
            reviewer_id="reviewer-001",
            decision=HumanDecisionType.APPROVE,
            reason="   ",
        )


def test_human_decision_binds_request_fingerprint(valid_request):
    decision = HumanDecision(
        request_id=valid_request.request_id,
        request_fingerprint=valid_request.fingerprint,
        reviewer_id="reviewer-001",
        decision=HumanDecisionType.APPROVE,
        reason="Synthetic evidence checked",
    )

    assert decision.request_fingerprint == valid_request.fingerprint
    assert decision.decision == HumanDecisionType.APPROVE


def test_result_cannot_claim_execution_without_side_effect():
    with pytest.raises(ValueError):
        SupervisionResult(
            request_id="CASE-007",
            status=RequestStatus.EXECUTED,
            route="policy_allowed",
            reason="Policy permitted",
            executed=True,
            side_effect_count=0,
        )


def test_non_executed_result_cannot_have_side_effects():
    with pytest.raises(ValueError):
        SupervisionResult(
            request_id="CASE-008",
            status=RequestStatus.REJECTED,
            route="mandatory_approval",
            reason="Reviewer rejected",
            executed=False,
            side_effect_count=1,
        )


def test_result_records_valid_execution():
    result = SupervisionResult(
        request_id="CASE-009",
        status=RequestStatus.EXECUTED,
        route="policy_allowed",
        reason="Policy permitted",
        executed=True,
        side_effect_count=1,
    )

    assert result.executed is True
    assert result.side_effect_count == 1


def test_request_is_immutable(valid_request):
    with pytest.raises(FrozenInstanceError):
        valid_request.request_id = "CHANGED"
