
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from supervision_examples.models import (
    HumanDecision,
    SupervisionRequest,
    SupervisionResult,
)


class EvidenceError(Exception):
    """Raised when evidence cannot be safely recorded."""


class EvidenceRecorder:
    """
    Writes privacy-conscious audit events and request snapshots.

    Only explicitly approved metadata is recorded. Request payloads,
    credentials, and other arbitrary input fields are never serialized.
    """

    def __init__(self, evidence_dir: str | Path):
        self.evidence_dir = Path(evidence_dir)
        self.traces_dir = self.evidence_dir / "traces"
        self.snapshots_dir = self.evidence_dir / "snapshots"

        self.traces_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

        self.trace_file = self.traces_dir / "workflow_events.jsonl"

    @staticmethod
    def _safe_request_id(request_id: str) -> str:
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", request_id)

        if not safe_id or safe_id in {".", ".."}:
            raise EvidenceError("Invalid request ID for evidence filename")

        return safe_id

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _serialize_event(
        self,
        event_type: str,
        request: SupervisionRequest,
        result: SupervisionResult | None = None,
        decision: HumanDecision | None = None,
    ) -> dict[str, Any]:
        if not isinstance(event_type, str) or not event_type.strip():
            raise EvidenceError("event_type must be a non-empty string")

        if not isinstance(request, SupervisionRequest):
            raise EvidenceError("A valid request is required")

        event = {
            "timestamp": self._timestamp(),
            "event_type": event_type,
            "request_id": request.request_id,
            "request_fingerprint": request.fingerprint,
            "action": request.action.value,
            "impact": request.impact.value,
            "reversible": request.reversible,
            "confidence": float(request.confidence),
        }

        if result is not None:
            if not isinstance(result, SupervisionResult):
                raise EvidenceError("Invalid supervision result")

            event["result"] = {
                "status": result.status.value,
                "route": result.route,
                "reason": result.reason,
                "executed": result.executed,
                "side_effect_count": result.side_effect_count,
                "reviewer_id": result.reviewer_id,
            }

        if decision is not None:
            if not isinstance(decision, HumanDecision):
                raise EvidenceError("Invalid human decision")

            event["human_decision"] = {
                "reviewer_id": decision.reviewer_id,
                "decision": decision.decision.value,
                "reason": decision.reason,
                "decided_at": decision.decided_at.isoformat(),
            }

        return event

    def record_event(
        self,
        event_type: str,
        request: SupervisionRequest,
        result: SupervisionResult | None = None,
        decision: HumanDecision | None = None,
    ) -> dict[str, Any]:
        event = self._serialize_event(
            event_type=event_type,
            request=request,
            result=result,
            decision=decision,
        )

        try:
            with self.trace_file.open("a", encoding="utf-8") as file:
                file.write(
                    json.dumps(event, sort_keys=True) + "\n"
                )
        except OSError as exc:
            raise EvidenceError("Unable to write evidence trace") from exc

        return event

    def write_snapshot(
        self,
        request: SupervisionRequest,
        result: SupervisionResult,
        decision: HumanDecision | None = None,
    ) -> Path:
        event = self._serialize_event(
            event_type="request_snapshot",
            request=request,
            result=result,
            decision=decision,
        )

        snapshot_path = (
            self.snapshots_dir
            / f"{self._safe_request_id(request.request_id)}.json"
        )

        temporary_path = snapshot_path.with_suffix(".json.tmp")

        try:
            temporary_path.write_text(
                json.dumps(event, indent=2, sort_keys=True),
                encoding="utf-8",
            )
            temporary_path.replace(snapshot_path)
        except OSError as exc:
            raise EvidenceError("Unable to write evidence snapshot") from exc

        return snapshot_path
