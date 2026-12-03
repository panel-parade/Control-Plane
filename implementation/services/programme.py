"""Programme read model: registers -> exceptions.Snapshot -> derived ledger and status.

No new state is stored here. The exception ledger is re-derived on every call with
``exceptions.detect`` + ``exceptions.reconcile``; ``manual_detections`` carries the
detections the spike raises explicitly (over-budget parking, re-investigation limit)
so they appear in the same derived ledger as detected ones.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Iterable, Optional

from exceptions import (
    AuditEntry,
    Detection,
    ExceptionRecord,
    ExceptionType,
    Responder,
    Snapshot,
    Thresholds,
    VerificationOutcome,
    VerificationSignal,
    WorkItem,
    WorkState,
    detect,
    reconcile,
)
from status.derive import ProjectStatus, derive_project_status, derive_programme_status


def parse_ts(value: str) -> datetime:
    ts = datetime.fromisoformat(value)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def utc(as_of: Optional[object] = None) -> datetime:
    if as_of is None:
        return datetime.now(timezone.utc)
    if isinstance(as_of, datetime):
        return as_of if as_of.tzinfo is not None else as_of.replace(tzinfo=timezone.utc)
    return parse_ts(str(as_of))


class ProgrammeState:
    """Read-only view of the whole programme built from the registers."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        thresholds: Optional[Thresholds] = None,
        overrides: Optional[dict] = None,
    ) -> None:
        self._conn = conn
        self.thresholds = thresholds or Thresholds()
        self.overrides = dict(overrides or {})

    def snapshot(self) -> Snapshot:
        items = tuple(
            WorkItem(
                work_id=row["work_id"],
                project_id=row["project_id"],
                assigned_to=row["assigned_to"],
                state=WorkState(row["state"]),
                last_update_ts=parse_ts(row["last_update_ts"]),
                required=bool(row["required"]),
            )
            for row in self._conn.execute(
                "SELECT * FROM work_items ORDER BY work_id").fetchall()
        )
        audit = tuple(
            AuditEntry(
                work_id=row["work_id"],
                old_state=WorkState(row["old_state"]) if row["old_state"] else None,
                new_state=WorkState(row["new_state"]),
                timestamp=parse_ts(row["timestamp"]),
            )
            for row in self._conn.execute(
                "SELECT * FROM audit_log ORDER BY audit_id").fetchall()
        )
        verifications = tuple(
            VerificationSignal(
                work_id=row["work_id"],
                outcome=VerificationOutcome.FAIL,
                failing_checks=(row["event_type"],),
                checked_ts=parse_ts(row["timestamp"]),
            )
            for row in self._conn.execute(
                "SELECT * FROM audit_log WHERE event_type = 'VERIFICATION_FAILURE' "
                "ORDER BY audit_id").fetchall()
        )
        return Snapshot(items, audit, verifications)

    def ledger(
        self,
        as_of: Optional[object] = None,
        manual_detections: Iterable[Detection] = (),
        snapshot: Optional[Snapshot] = None,
    ) -> tuple[ExceptionRecord, ...]:
        now = utc(as_of)
        snap = snapshot if snapshot is not None else self.snapshot()
        detections = tuple(sorted(
            tuple(detect(snap, now, self.thresholds, self.overrides))
            + tuple(self.escalations())
            + tuple(manual_detections),
            key=lambda d: (d.work_id, d.type.value),
        ))
        return reconcile((), detections, now)

    def escalations(self) -> tuple[Detection, ...]:
        """Open escalations, replayed as detections into the derived ledger."""
        return tuple(
            Detection(
                work_id=row["work_id"],
                project_id=row["project_id"],
                type=ExceptionType(row["exception_type"]),
                responder=Responder.INTENT_OWNER,
                detail=row["detail"],
            )
            for row in self._conn.execute(
                "SELECT * FROM escalations WHERE status = 'open' ORDER BY escalation_id"
            ).fetchall()
        )

    def raise_escalation(
        self,
        escalation_id: str,
        project_id: str,
        work_id: str,
        detail: str,
        raised_by: str,
        exception_type: ExceptionType = ExceptionType.PROGRESS_GAP,
        *,
        raised_ts: Optional[str] = None,
    ) -> Detection:
        """Persist an Intent-Owner escalation and return it as a detection."""
        self._conn.execute(
            """INSERT INTO escalations
               (escalation_id, project_id, work_id, exception_type, detail,
                raised_by, raised_ts, status, closed_ts)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'open', NULL)""",
            (escalation_id, project_id, work_id, exception_type.value, detail,
             raised_by, raised_ts or utc().isoformat()),
        )
        self._conn.commit()
        return Detection(work_id, project_id, exception_type, Responder.INTENT_OWNER, detail)

    def project_status(
        self,
        project_id: str,
        as_of: Optional[object] = None,
        ledger: Optional[tuple[ExceptionRecord, ...]] = None,
    ) -> ProjectStatus:
        return derive_project_status(
            self.snapshot(),
            ledger if ledger is not None else self.ledger(as_of),
            project_id,
            utc(as_of),
        )

    def programme_status(
        self,
        as_of: Optional[object] = None,
        ledger: Optional[tuple[ExceptionRecord, ...]] = None,
    ):
        return derive_programme_status(
            self.snapshot(),
            ledger if ledger is not None else self.ledger(as_of),
            utc(as_of),
        )

    def escalate(
        self, work_id: str, project_id: str, detail: str
    ) -> Detection:
        """Escalate to the Intent Owner and store the escalation record."""
        return self.raise_escalation(
            escalation_id=f"esc-{work_id}-{len(self.escalations()) + 1}",
            project_id=project_id,
            work_id=work_id,
            detail=detail,
            raised_by="programme-state",
        )
