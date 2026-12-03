
from pathlib import Path

import pytest
import yaml

from supervision_examples.classifier import (
    ClassificationError,
    RiskClassifier,
)
from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    SupervisionRequest,
)


POLICY_PATH = Path("policies/risk_routes.yaml")


def make_request(
    request_id="POLICY-001",
    action=ActionType.PASSWORD_RESET,
    impact=ImpactLevel.LOW,
    reversible=True,
    confidence=0.95,
):
    return SupervisionRequest(
        request_id=request_id,
        action=action,
        impact=impact,
        reversible=reversible,
        confidence=confidence,
        requester_id="synthetic-user",
        subject_ref="synthetic-account",
        payload={"source": "policy-test"},
    )


def write_policy(tmp_path, config):
    path = tmp_path / "policy.yaml"
    path.write_text(
        yaml.safe_dump(config),
        encoding="utf-8",
    )
    return path


def load_policy_config():
    with POLICY_PATH.open("r", encoding="utf-8") as file:
        return yaml.safe_load(file)


def test_password_reset_uses_policy_allowed_route():
    classifier = RiskClassifier(POLICY_PATH)

    result = classifier.classify(make_request())

    assert result.route == "policy_allowed"
    assert result.action == "password_reset"


def test_customer_refund_uses_sampled_review_route():
    classifier = RiskClassifier(POLICY_PATH)

    request = make_request(
        action=ActionType.CUSTOMER_REFUND,
        impact=ImpactLevel.MEDIUM,
    )

    result = classifier.classify(request)

    assert result.route == "sampled_review"


def test_account_closure_requires_mandatory_approval():
    classifier = RiskClassifier(POLICY_PATH)

    request = make_request(
        action=ActionType.ACCOUNT_CLOSURE,
        impact=ImpactLevel.HIGH,
        reversible=False,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"


def test_low_confidence_request_is_escalated():
    classifier = RiskClassifier(POLICY_PATH)

    request = make_request(confidence=0.79)

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"
    assert result.reason == "Confidence below policy threshold"


def test_confidence_at_threshold_is_not_escalated():
    classifier = RiskClassifier(POLICY_PATH)

    request = make_request(confidence=0.80)

    result = classifier.classify(request)

    assert result.route == "policy_allowed"


def test_excessive_impact_is_escalated():
    classifier = RiskClassifier(POLICY_PATH)

    request = make_request(
        action=ActionType.PASSWORD_RESET,
        impact=ImpactLevel.HIGH,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"
    assert result.reason == "Impact exceeds action policy allowance"


def test_irreversible_action_is_escalated_when_reversibility_required():
    classifier = RiskClassifier(POLICY_PATH)

    request = make_request(
        action=ActionType.PASSWORD_RESET,
        reversible=False,
    )

    result = classifier.classify(request)

    assert result.route == "mandatory_approval"
    assert result.reason == "Required reversibility condition not met"


def test_missing_policy_file_is_rejected(tmp_path):
    missing_path = tmp_path / "missing.yaml"

    with pytest.raises(ClassificationError, match="Policy file not found"):
        RiskClassifier(missing_path)


def test_invalid_yaml_is_rejected(tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_text("routes: [invalid", encoding="utf-8")

    with pytest.raises(ClassificationError, match="Invalid YAML policy"):
        RiskClassifier(path)


@pytest.mark.parametrize(
    "config",
    [
        None,
        [],
        "invalid-policy",
    ],
)
def test_non_mapping_policy_is_rejected(tmp_path, config):
    path = tmp_path / "policy.yaml"
    path.write_text(
        yaml.safe_dump(config),
        encoding="utf-8",
    )

    with pytest.raises(ClassificationError, match="Policy must contain a mapping"):
        RiskClassifier(path)


def test_missing_confidence_policy_is_rejected(tmp_path):
    config = load_policy_config()
    config.pop("confidence")

    path = write_policy(tmp_path, config)

    with pytest.raises(ClassificationError, match="Missing confidence policy"):
        RiskClassifier(path)


def test_missing_routes_policy_is_rejected(tmp_path):
    config = load_policy_config()
    config.pop("routes")

    path = write_policy(tmp_path, config)

    with pytest.raises(ClassificationError, match="Missing routes policy"):
        RiskClassifier(path)


@pytest.mark.parametrize(
    "threshold",
    [
        -0.1,
        1.1,
        "0.8",
        True,
        None,
    ],
)
def test_invalid_confidence_threshold_is_rejected(tmp_path, threshold):
    config = load_policy_config()
    config["confidence"]["minimum_for_automatic_action"] = threshold

    path = write_policy(tmp_path, config)

    with pytest.raises(
        ClassificationError,
        match="Invalid automatic-action confidence threshold",
    ):
        RiskClassifier(path)



def test_unknown_action_without_policy_route_is_rejected():
    classifier = RiskClassifier(POLICY_PATH)

    request = SupervisionRequest(
        request_id="POLICY-UNKNOWN-001",
        action=ActionType.PASSWORD_RESET,
        impact=ImpactLevel.LOW,
        reversible=True,
        confidence=0.95,
        requester_id="synthetic-user",
        subject_ref="synthetic-account",
        payload={"source": "policy-test"},
    )

    # Keep the request valid, but simulate an action without a policy route.
    object.__setattr__(
        request,
        "action",
        type("UnknownAction", (), {"value": "unknown_action"})(),
    )

    with pytest.raises(
        ClassificationError,
        match="No policy route defined",
    ):
        classifier.classify(request)


def test_invalid_impact_policy_is_rejected(tmp_path):
    config = load_policy_config()
    config["routes"]["password_reset"]["allowed_impact"] = "critical"

    path = write_policy(tmp_path, config)
    classifier = RiskClassifier(path)

    with pytest.raises(ClassificationError, match="Invalid impact policy"):
        classifier.classify(make_request())


def test_invalid_reversibility_policy_is_rejected(tmp_path):
    config = load_policy_config()
    config["routes"]["password_reset"]["reversible_required"] = "yes"

    path = write_policy(tmp_path, config)
    classifier = RiskClassifier(path)

    with pytest.raises(
        ClassificationError,
        match="Invalid reversibility policy",
    ):
        classifier.classify(make_request())


def test_invalid_supervision_route_is_rejected(tmp_path):
    config = load_policy_config()
    config["routes"]["password_reset"]["supervision"] = "automatic"

    path = write_policy(tmp_path, config)
    classifier = RiskClassifier(path)

    with pytest.raises(ClassificationError, match="Invalid supervision route"):
        classifier.classify(make_request())


def test_missing_policy_reason_is_rejected(tmp_path):
    config = load_policy_config()
    config["routes"]["password_reset"]["reason"] = ""

    path = write_policy(tmp_path, config)
    classifier = RiskClassifier(path)

    with pytest.raises(ClassificationError, match="Missing policy reason"):
        classifier.classify(make_request())
