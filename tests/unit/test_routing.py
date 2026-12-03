
import pytest

from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    RequestStatus,
    SupervisionRequest,
)
from supervision_examples.classifier import (
    RiskClassifier,
    ClassificationError,
)
from supervision_examples.routing import SupervisionRouter


@pytest.fixture
def classifier():
    return RiskClassifier("policies/risk_routes.yaml")


@pytest.fixture
def router(classifier):
    return SupervisionRouter(classifier)


def make_request(
    action,
    impact,
    reversible,
    confidence=0.95,
    request_id="TEST-001",
):
    return SupervisionRequest(
        request_id=request_id,
        action=action,
        impact=impact,
        reversible=reversible,
        confidence=confidence,
        requester_id="agent-001",
        subject_ref="synthetic-user",
        payload={"test_case": True},
    )


def test_password_reset_uses_policy_allowed_route(classifier):
    request = make_request(
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
    )

    result = classifier.classify(request)

    assert result.route == "policy_allowed"


def test_customer_refund_uses_sampled_review_route(classifier):
    request = make_request(
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    result = classifier.classify(request)

    assert result.route == "sampled_review"


def test_account_closure_requires_mandatory_approval(classifier):
    request = make_request(
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"


def test_low_confidence_escalates_password_reset(classifier):
    request = make_request(
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
        confidence=0.50,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"
    assert result.reason == "Confidence below policy threshold"


def test_excessive_impact_escalates_refund(classifier):
    request = make_request(
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.HIGH,
        True,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"


def test_irreversible_password_reset_escalates(classifier):
    request = make_request(
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        False,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"


def test_password_reset_result_is_policy_allowed(router):
    request = make_request(
        ActionType.PASSWORD_RESET,
        ImpactLevel.LOW,
        True,
    )

    assessment, result = router.route(request)

    assert assessment.route == "policy_allowed"
    assert result.status == RequestStatus.POLICY_ALLOWED
    assert result.executed is False
    assert result.side_effect_count == 0


def test_refund_result_waits_for_review(router):
    request = make_request(
        ActionType.CUSTOMER_REFUND,
        ImpactLevel.MEDIUM,
        True,
    )

    assessment, result = router.route(request)

    assert assessment.route == "sampled_review"
    assert result.status == RequestStatus.PENDING_REVIEW
    assert result.executed is False


def test_account_closure_result_waits_for_review(router):
    request = make_request(
        ActionType.ACCOUNT_CLOSURE,
        ImpactLevel.HIGH,
        False,
    )

    assessment, result = router.route(request)

    assert assessment.route == "mandatory_approval"
    assert result.status == RequestStatus.PENDING_REVIEW
    assert result.executed is False


def test_invalid_request_type_is_rejected(classifier):
    with pytest.raises(ClassificationError):
        classifier.classify({"action": "password_reset"})
