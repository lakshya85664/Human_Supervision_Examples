
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from supervision_examples.models import (
    HumanDecision,
    HumanDecisionType,
    RequestStatus,
    SupervisionRequest,
    utc_now,
)


class ApprovalError(Exception):
    """Base error for approval workflow failures."""


class UnauthorizedReviewerError(ApprovalError):
    """Raised when a reviewer is not authorized."""


class SelfApprovalError(UnauthorizedReviewerError):
    """Raised when a requester attempts to approve their own request."""


class ApprovalExpiredError(ApprovalError):
    """Raised when a review deadline has passed."""


class DuplicateDecisionError(ApprovalError):
    """Raised when a completed review is submitted again."""


class RequestBindingError(ApprovalError):
    """Raised when the reviewed request differs from the original request."""


class InvalidReviewStateError(ApprovalError):
    """Raised when a request is not awaiting review."""


@dataclass
class ReviewRecord:
    request: SupervisionRequest
    request_fingerprint: str
    submitted_at: datetime
    deadline: datetime
    status: RequestStatus = RequestStatus.PENDING_REVIEW
    decision: HumanDecision | None = None


class DeterministicReviewerAdapter:
    """
    Test/demo adapter.

    A configured decision is returned for a request ID.
    Missing entries simulate no reviewer response.
    This adapter is not a real identity or notification service.
    """

    def __init__(self, decisions: dict[str, dict] | None = None):
        self.decisions = decisions or {}

    def get_decision(self, request: SupervisionRequest):
        return self.decisions.get(request.request_id)


class ApprovalManager:

    def __init__(
        self,
        authorized_reviewers: set[str],
        timeout_seconds: int = 300,
        clock: Callable[[], datetime] | None = None,
    ):
        if not authorized_reviewers:
            raise ValueError("At least one authorized reviewer is required")

        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, int)
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be a positive integer")

        self.authorized_reviewers = frozenset(authorized_reviewers)
        self.timeout_seconds = timeout_seconds
        self.clock = clock or utc_now

        self.pending: dict[str, ReviewRecord] = {}
        self.completed: dict[str, ReviewRecord] = {}

    def submit(self, request: SupervisionRequest) -> ReviewRecord:
        if not isinstance(request, SupervisionRequest):
            raise ApprovalError("A valid SupervisionRequest is required")

        request_id = request.request_id

        if request_id in self.pending or request_id in self.completed:
            raise DuplicateDecisionError(
                "Request has already been submitted for review"
            )

        now = self.clock()

        if now.tzinfo is None or now.utcoffset() is None:
            raise ApprovalError("Approval clock must return timezone-aware time")

        record = ReviewRecord(
            request=request,
            request_fingerprint=request.fingerprint,
            submitted_at=now,
            deadline=now + timedelta(seconds=self.timeout_seconds),
        )

        self.pending[request_id] = record
        return record

    def _get_pending(self, request_id: str) -> ReviewRecord:
        if request_id in self.completed:
            raise DuplicateDecisionError(
                "Review decision has already been completed"
            )

        record = self.pending.get(request_id)

        if record is None:
            raise InvalidReviewStateError(
                "Request is not awaiting human review"
            )

        return record

    def _expire_if_due(self, record: ReviewRecord) -> bool:
        now = self.clock()

        if now.tzinfo is None or now.utcoffset() is None:
            raise ApprovalError("Approval clock must return timezone-aware time")

        if now >= record.deadline:
            record.status = RequestStatus.EXPIRED
            self.pending.pop(record.request.request_id, None)
            self.completed[record.request.request_id] = record
            return True

        return False

    def review(
        self,
        request_id: str,
        reviewer_id: str,
        decision: HumanDecisionType,
        reason: str,
        request_fingerprint: str,
    ) -> HumanDecision:

        record = self._get_pending(request_id)

        if reviewer_id not in self.authorized_reviewers:
            raise UnauthorizedReviewerError(
                "Reviewer is not authorized"
            )

        if reviewer_id == record.request.requester_id:
            raise SelfApprovalError(
                "Requester cannot review their own request"
            )

        if self._expire_if_due(record):
            raise ApprovalExpiredError(
                "Review deadline has expired"
            )

        # Detect mutation of the original request after submission.
        if record.request.fingerprint != record.request_fingerprint:
            raise RequestBindingError(
                "Original request changed after review submission"
            )

        # Bind the review decision to the original request snapshot.
        if request_fingerprint != record.request_fingerprint:
            raise RequestBindingError(
                "Decision fingerprint does not match submitted request"
            )

        if not isinstance(decision, HumanDecisionType):
            raise ApprovalError("Invalid human decision")

        if not isinstance(reason, str) or not reason.strip():
            raise ApprovalError("A non-empty review reason is required")

        human_decision = HumanDecision(
            request_id=request_id,
            request_fingerprint=record.request_fingerprint,
            reviewer_id=reviewer_id,
            decision=decision,
            reason=reason.strip(),
            decided_at=self.clock(),
        )

        record.decision = human_decision
        record.status = (
            RequestStatus.APPROVED
            if decision == HumanDecisionType.APPROVE
            else RequestStatus.REJECTED
        )

        self.pending.pop(request_id, None)
        self.completed[request_id] = record

        return human_decision

    def expire_pending(self) -> list[str]:
        expired_ids = []

        for request_id, record in list(self.pending.items()):
            if self._expire_if_due(record):
                expired_ids.append(request_id)

        return expired_ids

    def get_status(self, request_id: str) -> RequestStatus:
        if request_id in self.completed:
            return self.completed[request_id].status

        if request_id in self.pending:
            return self.pending[request_id].status

        raise InvalidReviewStateError("Unknown review request")

    def apply_adapter(
        self,
        request_id: str,
        adapter: DeterministicReviewerAdapter,
    ) -> HumanDecision | None:
        record = self._get_pending(request_id)

        response = adapter.get_decision(record.request)

        # No response is not approval. Leave it pending until timeout.
        if response is None:
            self._expire_if_due(record)
            return None

        return self.review(
            request_id=request_id,
            reviewer_id=response.get("reviewer_id", ""),
            decision=response.get("decision"),
            reason=response.get("reason", ""),
            request_fingerprint=response.get("request_fingerprint", ""),
        )
