
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from supervision_examples.models import (
    ActionType,
    HumanDecision,
    HumanDecisionType,
    RequestStatus,
    SupervisionRequest,
    utc_now,
)


class ExecutionError(Exception):
    """Base error for execution failures."""


class ExecutionNotAuthorizedError(ExecutionError):
    """Raised when execution lacks valid authorization."""


class DuplicateExecutionError(ExecutionError):
    """Raised when an action has already been executed."""


class RequestConflictError(ExecutionError):
    """Raised when a request ID is reused with different content."""


@dataclass(frozen=True)
class ExecutionReceipt:
    request_id: str
    request_fingerprint: str
    action: str
    status: RequestStatus
    side_effect_count: int
    simulated_effect: str
    executed_at: datetime


class ActionExecutor:

    def __init__(self):
        self.executions: dict[str, ExecutionReceipt] = {}
        self.fingerprints: dict[str, str] = {}
        self.execution_count = 0

    @staticmethod
    def _simulate_action(request: SupervisionRequest) -> str:
        """
        Simulate an action without contacting a real external service.
        No credentials or real customer information are used.
        """

        if request.action == ActionType.PASSWORD_RESET:
            return "SIMULATED_PASSWORD_RESET_LINK_CREATED"

        if request.action == ActionType.CUSTOMER_REFUND:
            return "SIMULATED_REFUND_RECORDED"

        if request.action == ActionType.ACCOUNT_CLOSURE:
            return "SIMULATED_ACCOUNT_CLOSURE_RECORDED"

        raise ExecutionError("Unsupported action")

    def execute(
        self,
        request: SupervisionRequest,
        authorization: RequestStatus,
        approved_fingerprint: str | None = None,
        human_decision: HumanDecision | None = None,
    ) -> ExecutionReceipt:

        if not isinstance(request, SupervisionRequest):
            raise ExecutionNotAuthorizedError(
                "A valid request is required"
            )

        if authorization not in {
            RequestStatus.POLICY_ALLOWED,
            RequestStatus.APPROVED,
        }:
            raise ExecutionNotAuthorizedError(
                "Request does not have execution authorization"
            )

        fingerprint = request.fingerprint

        if authorization == RequestStatus.APPROVED:
            if human_decision is None:
                raise ExecutionNotAuthorizedError(
                    "Human approval evidence is required"
                )

            if human_decision.decision != HumanDecisionType.APPROVE:
                raise ExecutionNotAuthorizedError(
                    "Human decision is not an approval"
                )

            if human_decision.request_id != request.request_id:
                raise ExecutionNotAuthorizedError(
                    "Approval request ID does not match"
                )

            if human_decision.request_fingerprint != fingerprint:
                raise ExecutionNotAuthorizedError(
                    "Approval fingerprint does not match request"
                )

            if approved_fingerprint != fingerprint:
                raise ExecutionNotAuthorizedError(
                    "Approved request fingerprint does not match"
                )

            if human_decision.reviewer_id == request.requester_id:
                raise ExecutionNotAuthorizedError(
                    "Requester cannot authorize their own action"
                )

        elif authorization == RequestStatus.POLICY_ALLOWED:
            if request.action == ActionType.ACCOUNT_CLOSURE:
                raise ExecutionNotAuthorizedError(
                    "Account closure requires mandatory human approval"
                )

            if approved_fingerprint is not None:
                raise ExecutionNotAuthorizedError(
                    "Policy execution must not carry an approval override"
                )

        request_id = request.request_id

        if request_id in self.executions:
            if self.fingerprints[request_id] != fingerprint:
                raise RequestConflictError(
                    "Request ID reused with different request content"
                )

            raise DuplicateExecutionError(
                "Request has already been executed"
            )

        effect = self._simulate_action(request)

        receipt = ExecutionReceipt(
            request_id=request_id,
            request_fingerprint=fingerprint,
            action=request.action.value,
            status=RequestStatus.EXECUTED,
            side_effect_count=1,
            simulated_effect=effect,
            executed_at=utc_now(),
        )

        self.executions[request_id] = receipt
        self.fingerprints[request_id] = fingerprint
        self.execution_count += 1

        return receipt
