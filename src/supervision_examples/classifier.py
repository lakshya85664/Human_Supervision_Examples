
from dataclasses import dataclass
from pathlib import Path

import yaml

from supervision_examples.models import (
    ActionType,
    ImpactLevel,
    SupervisionRequest,
)


IMPACT_ORDER = {
    ImpactLevel.LOW: 1,
    ImpactLevel.MEDIUM: 2,
    ImpactLevel.HIGH: 3,
}


class ClassificationError(Exception):
    """Raised when a request cannot be classified safely."""


@dataclass(frozen=True)
class RiskAssessment:
    request_id: str
    action: str
    route: str
    reason: str
    confidence: float
    impact: str
    reversible: bool


class RiskClassifier:

    def __init__(self, policy_path: str | Path):
        path = Path(policy_path)

        if not path.exists():
            raise ClassificationError(
                f"Policy file not found: {path}"
            )

        try:
            with path.open("r", encoding="utf-8") as file:
                config = yaml.safe_load(file)
        except yaml.YAMLError as exc:
            raise ClassificationError(
                "Invalid YAML policy"
            ) from exc

        if not isinstance(config, dict):
            raise ClassificationError(
                "Policy must contain a mapping"
            )

        confidence = config.get("confidence")
        routes = config.get("routes")

        if not isinstance(confidence, dict):
            raise ClassificationError(
                "Missing confidence policy"
            )

        if not isinstance(routes, dict):
            raise ClassificationError(
                "Missing routes policy"
            )

        threshold = confidence.get(
            "minimum_for_automatic_action"
        )

        if (
            isinstance(threshold, bool)
            or not isinstance(threshold, (int, float))
            or not 0 <= threshold <= 1
        ):
            raise ClassificationError(
                "Invalid automatic-action confidence threshold"
            )

        self.minimum_confidence = float(threshold)
        self.routes = routes

    def classify(
        self,
        request: SupervisionRequest,
    ) -> RiskAssessment:

        if not isinstance(request, SupervisionRequest):
            raise ClassificationError(
                "A valid SupervisionRequest is required"
            )

        action_key = request.action.value
        rule = self.routes.get(action_key)

        if not isinstance(rule, dict):
            raise ClassificationError(
                f"No policy route defined for {action_key}"
            )

        required_impact = rule.get("allowed_impact")
        reversible_required = rule.get("reversible_required")
        supervision = rule.get("supervision")
        reason = rule.get("reason")

        if required_impact not in IMPACT_ORDER:
            raise ClassificationError(
                f"Invalid impact policy for {action_key}"
            )

        if not isinstance(reversible_required, bool):
            raise ClassificationError(
                f"Invalid reversibility policy for {action_key}"
            )

        if supervision not in {
            "policy_allowed",
            "sampled_review",
            "mandatory_approval",
        }:
            raise ClassificationError(
                f"Invalid supervision route for {action_key}"
            )

        if not isinstance(reason, str) or not reason.strip():
            raise ClassificationError(
                f"Missing policy reason for {action_key}"
            )

        route = supervision
        explanation = reason

        # Confidence below the configured floor always escalates.
        if request.confidence < self.minimum_confidence:
            route = "mandatory_approval"
            explanation = "Confidence below policy threshold"

        # A request with greater impact than its action policy permits
        # must receive mandatory human approval.
        elif (
            IMPACT_ORDER[request.impact]
            > IMPACT_ORDER[ImpactLevel(required_impact)]
        ):
            route = "mandatory_approval"
            explanation = "Impact exceeds action policy allowance"

        # Actions requiring reversibility cannot proceed when
        # the request is marked irreversible.
        elif reversible_required and not request.reversible:
            route = "mandatory_approval"
            explanation = "Required reversibility condition not met"

        return RiskAssessment(
            request_id=request.request_id,
            action=action_key,
            route=route,
            reason=explanation,
            confidence=request.confidence,
            impact=request.impact.value,
            reversible=request.reversible,
        )
