
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from typing import Any


class ActionType(str, Enum):
    PASSWORD_RESET = "password_reset"
    CUSTOMER_REFUND = "customer_refund"
    ACCOUNT_CLOSURE = "account_closure"


class ImpactLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RequestStatus(str, Enum):
    RECEIVED = "received"
    POLICY_ALLOWED = "policy_allowed"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    EXECUTED = "executed"
    PARTIAL = "partial"
    FAILED = "failed"


class HumanDecisionType(str, Enum):
    APPROVE = "approve"
    REJECT = "reject"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _validate_text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _contains_forbidden_secret_key(value: Any) -> bool:
    """Reject obvious secret-bearing fields from synthetic request payloads."""
    forbidden = {
        "password",
        "new_password",
        "temporary_password",
        "secret",
        "api_key",
        "access_token",
        "refresh_token",
        "credential",
        "credentials",
    }

    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in forbidden:
                return True
            if _contains_forbidden_secret_key(item):
                return True

    elif isinstance(value, (list, tuple)):
        return any(_contains_forbidden_secret_key(item) for item in value)

    return False


@dataclass(frozen=True)
class SupervisionRequest:
    request_id: str
    action: ActionType
    impact: ImpactLevel
    reversible: bool
    confidence: float
    requester_id: str
    subject_ref: str
    payload: dict[str, Any]
    created_at: datetime = field(default_factory=utc_now)

    def __post_init__(self):
        _validate_text("request_id", self.request_id)
        _validate_text("requester_id", self.requester_id)
        _validate_text("subject_ref", self.subject_ref)

        if not isinstance(self.action, ActionType):
            raise ValueError("action must be an ActionType")

        if not isinstance(self.impact, ImpactLevel):
            raise ValueError("impact must be an ImpactLevel")

        if not isinstance(self.reversible, bool):
            raise ValueError("reversible must be a boolean")

        if (
            isinstance(self.confidence, bool)
            or not isinstance(self.confidence, (int, float))
            or not math.isfinite(self.confidence)
            or not 0.0 <= self.confidence <= 1.0
        ):
            raise ValueError("confidence must be a finite number from 0 to 1")

        if not isinstance(self.payload, dict):
            raise ValueError("payload must be a dictionary")

        if _contains_forbidden_secret_key(self.payload):
            raise ValueError(
                "Secret or credential fields must not be included in payload"
            )

        if not isinstance(self.created_at, datetime):
            raise ValueError("created_at must be a datetime")

        if (
            self.created_at.tzinfo is None
            or self.created_at.utcoffset() is None
        ):
            raise ValueError("created_at must be timezone-aware")

    @property
    def fingerprint(self) -> str:
        """Stable digest binding a decision to this exact request."""
        canonical = {
            "request_id": self.request_id,
            "action": self.action.value,
            "impact": self.impact.value,
            "reversible": self.reversible,
            "confidence": float(self.confidence),
            "requester_id": self.requester_id,
            "subject_ref": self.subject_ref,
            "payload": self.payload,
        }

        encoded = json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")

        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class HumanDecision:
    request_id: str
    request_fingerprint: str
    reviewer_id: str
    decision: HumanDecisionType
    reason: str
    decided_at: datetime = field(default_factory=utc_now)

    def __post_init__(self):
        _validate_text("request_id", self.request_id)
        _validate_text("request_fingerprint", self.request_fingerprint)
        _validate_text("reviewer_id", self.reviewer_id)
        _validate_text("reason", self.reason)

        if not isinstance(self.decision, HumanDecisionType):
            raise ValueError("decision must be a HumanDecisionType")

        if not isinstance(self.decided_at, datetime):
            raise ValueError("decided_at must be a datetime")

        if (
            self.decided_at.tzinfo is None
            or self.decided_at.utcoffset() is None
        ):
            raise ValueError("decided_at must be timezone-aware")


@dataclass(frozen=True)
class SupervisionResult:
    request_id: str
    status: RequestStatus
    route: str
    reason: str
    executed: bool = False
    side_effect_count: int = 0
    reviewer_id: str | None = None

    def __post_init__(self):
        _validate_text("request_id", self.request_id)
        _validate_text("route", self.route)
        _validate_text("reason", self.reason)

        if not isinstance(self.status, RequestStatus):
            raise ValueError("status must be a RequestStatus")

        if not isinstance(self.executed, bool):
            raise ValueError("executed must be a boolean")

        if (
            isinstance(self.side_effect_count, bool)
            or not isinstance(self.side_effect_count, int)
            or self.side_effect_count < 0
        ):
            raise ValueError("side_effect_count must be a non-negative integer")

        if self.executed and self.side_effect_count == 0:
            raise ValueError("Executed results must record a side effect")

        if not self.executed and self.side_effect_count != 0:
            raise ValueError("Non-executed results cannot record side effects")
