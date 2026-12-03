
from supervision_examples.classifier import (
    RiskClassifier,
    RiskAssessment,
)
from supervision_examples.models import (
    RequestStatus,
    SupervisionRequest,
    SupervisionResult,
)


class SupervisionRouter:

    def __init__(self, classifier: RiskClassifier):
        self.classifier = classifier

    def route(
        self,
        request: SupervisionRequest,
    ) -> tuple[RiskAssessment, SupervisionResult]:

        assessment = self.classifier.classify(request)

        if assessment.route == "policy_allowed":
            status = RequestStatus.POLICY_ALLOWED

        elif assessment.route in {
            "sampled_review",
            "mandatory_approval",
        }:
            status = RequestStatus.PENDING_REVIEW

        else:
            raise ValueError(
                f"Unsupported supervision route: {assessment.route}"
            )

        result = SupervisionResult(
            request_id=request.request_id,
            status=status,
            route=assessment.route,
            reason=assessment.reason,
            executed=False,
            side_effect_count=0,
        )

        return assessment, result
