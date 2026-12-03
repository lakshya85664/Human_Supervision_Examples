
import hashlib
from typing import Callable

from supervision_examples.models import (
    HumanDecision,
    HumanDecisionType,
    RequestStatus,
    SupervisionRequest,
    SupervisionResult,
)
from supervision_examples.classifier import RiskClassifier
from supervision_examples.routing import SupervisionRouter
from supervision_examples.approval import (
    ApprovalManager,
    DeterministicReviewerAdapter,
    ApprovalExpiredError,
)
from supervision_examples.executor import (
    ActionExecutor,
    ExecutionError,
)
from supervision_examples.evidence import EvidenceRecorder


class WorkflowError(Exception):
    """Base error for workflow failures."""


class DuplicateRequestError(WorkflowError):
    """Raised when a request is processed more than once."""


class SupervisionWorkflow:

    def __init__(
        self,
        policy_path: str,
        authorized_reviewers: set[str],
        sample_rate: float = 1.0,
        timeout_seconds: int = 300,
        clock: Callable | None = None,
        evidence_dir: str = "evidence",
    ):
        if (
            isinstance(sample_rate, bool)
            or not isinstance(sample_rate, (int, float))
            or not 0.0 <= sample_rate <= 1.0
        ):
            raise ValueError("sample_rate must be between 0 and 1")

        self.classifier = RiskClassifier(policy_path)
        self.router = SupervisionRouter(self.classifier)

        self.approvals = ApprovalManager(
            authorized_reviewers=authorized_reviewers,
            timeout_seconds=timeout_seconds,
            clock=clock,
        )

        self.executor = ActionExecutor()
        self.sample_rate = float(sample_rate)

        self.evidence = EvidenceRecorder(evidence_dir)

        self.requests: dict[str, SupervisionRequest] = {}
        self.assessments = {}
        self.results: dict[str, SupervisionResult] = {}

    def _is_selected_for_sample(self, request_id: str) -> bool:
        """Deterministic sampling based on request ID."""
        digest = hashlib.sha256(
            request_id.encode("utf-8")
        ).hexdigest()

        sample_value = int(digest[:8], 16) / 0xFFFFFFFF

        return sample_value < self.sample_rate

    def _record_evidence(
        self,
        event_type: str,
        request_id: str,
        decision: HumanDecision | None = None,
    ) -> None:
        """Write a workflow event and its latest state snapshot."""
        request = self.requests[request_id]
        result = self.results[request_id]

        self.evidence.record_event(
            event_type=event_type,
            request=request,
            result=result,
            decision=decision,
        )

        self.evidence.write_snapshot(
            request=request,
            result=result,
            decision=decision,
        )

    def process(self, request: SupervisionRequest) -> SupervisionResult:
        if not isinstance(request, SupervisionRequest):
            raise WorkflowError("A valid request is required")

        request_id = request.request_id

        if request_id in self.requests:
            raise DuplicateRequestError(
                "Request has already been processed"
            )

        assessment, routed_result = self.router.route(request)

        self.requests[request_id] = request
        self.assessments[request_id] = assessment

        # Policy-allowed actions execute without human review.
        if assessment.route == "policy_allowed":
            receipt = self.executor.execute(
                request,
                RequestStatus.POLICY_ALLOWED,
            )

            result = SupervisionResult(
                request_id=request_id,
                status=RequestStatus.EXECUTED,
                route=assessment.route,
                reason=assessment.reason,
                executed=True,
                side_effect_count=receipt.side_effect_count,
            )

            self.results[request_id] = result
            self._record_evidence(
                "request_processed",
                request_id,
            )
            return result

        # A sampled-review route may be selected or skipped.
        if assessment.route == "sampled_review":
            if not self._is_selected_for_sample(request_id):
                receipt = self.executor.execute(
                    request,
                    RequestStatus.POLICY_ALLOWED,
                )

                result = SupervisionResult(
                    request_id=request_id,
                    status=RequestStatus.EXECUTED,
                    route="sampled_review_skipped",
                    reason="Request was not selected for sampled review",
                    executed=True,
                    side_effect_count=receipt.side_effect_count,
                )

                self.results[request_id] = result
                self._record_evidence(
                    "request_processed",
                    request_id,
                )
                return result

        # Sampled and mandatory review both enter the approval queue.
        self.approvals.submit(request)

        result = SupervisionResult(
            request_id=request_id,
            status=RequestStatus.PENDING_REVIEW,
            route=assessment.route,
            reason=assessment.reason,
            executed=False,
            side_effect_count=0,
        )

        self.results[request_id] = result
        self._record_evidence(
            "review_requested",
            request_id,
        )
        return result

    def _complete_decision(
        self,
        request_id: str,
        human_decision: HumanDecision,
    ) -> SupervisionResult:
        """Apply an already-recorded human decision exactly once."""
        request = self.requests.get(request_id)

        if request is None:
            raise WorkflowError("Unknown request")

        current = self.results[request_id]

        if current.status != RequestStatus.PENDING_REVIEW:
            raise WorkflowError(
                "Request is not awaiting human review"
            )

        reviewer_id = human_decision.reviewer_id

        if human_decision.decision == HumanDecisionType.REJECT:
            result = SupervisionResult(
                request_id=request_id,
                status=RequestStatus.REJECTED,
                route=current.route,
                reason=human_decision.reason,
                executed=False,
                side_effect_count=0,
                reviewer_id=reviewer_id,
            )

            self.results[request_id] = result
            self._record_evidence(
                "human_rejected",
                request_id,
                human_decision,
            )
            return result

        try:
            receipt = self.executor.execute(
                request=request,
                authorization=RequestStatus.APPROVED,
                approved_fingerprint=human_decision.request_fingerprint,
                human_decision=human_decision,
            )
        except ExecutionError as exc:
            result = SupervisionResult(
                request_id=request_id,
                status=RequestStatus.FAILED,
                route=current.route,
                reason=f"Execution failed: {exc}",
                executed=False,
                side_effect_count=0,
                reviewer_id=reviewer_id,
            )

            self.results[request_id] = result
            self._record_evidence(
                "approved_execution_failed",
                request_id,
                human_decision,
            )
            return result

        result = SupervisionResult(
            request_id=request_id,
            status=RequestStatus.EXECUTED,
            route=current.route,
            reason=human_decision.reason,
            executed=True,
            side_effect_count=receipt.side_effect_count,
            reviewer_id=reviewer_id,
        )

        self.results[request_id] = result
        self._record_evidence(
            "human_approved",
            request_id,
            human_decision,
        )
        return result

    def submit_review(
        self,
        request_id: str,
        reviewer_id: str,
        decision: HumanDecisionType,
        reason: str,
        request_fingerprint: str,
    ) -> SupervisionResult:

        request = self.requests.get(request_id)

        if request is None:
            raise WorkflowError("Unknown request")

        current = self.results[request_id]

        if current.status != RequestStatus.PENDING_REVIEW:
            raise WorkflowError(
                "Request is not awaiting human review"
            )

        human_decision = self.approvals.review(
            request_id=request_id,
            reviewer_id=reviewer_id,
            decision=decision,
            reason=reason,
            request_fingerprint=request_fingerprint,
        )

        return self._complete_decision(
            request_id,
            human_decision,
        )

    def apply_reviewer_adapter(
        self,
        request_id: str,
        adapter: DeterministicReviewerAdapter,
    ) -> SupervisionResult | None:

        current = self.results.get(request_id)

        if current is None:
            raise WorkflowError("Unknown request")

        if current.status != RequestStatus.PENDING_REVIEW:
            raise WorkflowError(
                "Request is not awaiting human review"
            )

        try:
            decision = self.approvals.apply_adapter(
                request_id,
                adapter,
            )
        except ApprovalExpiredError:
            self._mark_expired(request_id)
            return self.results[request_id]

        if decision is None:
            status = self.approvals.get_status(request_id)

            if status == RequestStatus.EXPIRED:
                self._mark_expired(request_id)

            return self.results[request_id]

        # The adapter already recorded this decision.
        # Reuse it instead of submitting it a second time.
        return self._complete_decision(
            request_id,
            decision,
        )

    def _mark_expired(self, request_id: str):
        current = self.results[request_id]

        self.results[request_id] = SupervisionResult(
            request_id=request_id,
            status=RequestStatus.EXPIRED,
            route=current.route,
            reason="Human review timed out; no approval received",
            executed=False,
            side_effect_count=0,
        )

        self._record_evidence(
            "review_expired",
            request_id,
        )

    def expire_pending(self) -> list[str]:
        expired = self.approvals.expire_pending()

        for request_id in expired:
            self._mark_expired(request_id)

        return expired

    def get_status(self, request_id: str) -> SupervisionResult:
        if request_id not in self.results:
            raise WorkflowError("Unknown request")

        return self.results[request_id]
