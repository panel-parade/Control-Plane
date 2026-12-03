"""Pre-Investigation Check (ADR-006 §1.5).

Runs before any investigation is claimed. Rules are evaluated in order and the
first refusal wins:

1. duplicate_open_observation - an open observation of the same kind already
   exists for the same (project_id, work_id).
2. no_new_evidence            - nothing has been attached as evidence since the
   last observation recorded for that item.
3. trigger_invalid            - the recorded trigger no longer holds (it must be
   an open observation of this item or an open exception in the derived ledger).
4. reinvestigation_limit      - the item already has the permitted number of
   granted investigations (default 2); raises an exception for Intent Owner attention.

Every refusal is itself recorded as an observation carrying its reason. Refusals
are the primary success signal of the spike.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Mapping, Optional

from services.observations import OPERATIONAL_KINDS, ObservationRegistry
from services.programme import ProgrammeState, utc

DEFAULT_INVESTIGATION_LIMIT = 2
REFUSAL_CODES = (
    "duplicate_open_observation",
    "no_new_evidence",
    "trigger_invalid",
    "reinvestigation_limit",
)
GRANTED = "granted"


@dataclass(frozen=True)
class GateDecision:
    granted: bool
    code: str
    reason: str
    project_id: str
    work_id: str
    kind: str
    blocking_observation_id: Optional[str] = None
    investigation_id: Optional[str] = None
    refusal_observation_id: Optional[str] = None


def limit_for(
    project_id: str, default: int = DEFAULT_INVESTIGATION_LIMIT,
    overrides: Optional[Mapping[str, int]] = None,
) -> int:
    """Per-project investigation limit, mirroring exceptions.thresholds_for."""
    overrides = overrides or {}
    if project_id in overrides:
        limit = int(overrides[project_id])
        if limit < 1:
            raise ValueError(f"investigation limit must be >= 1 for {project_id}")
        return limit
    return int(default)


class InvestigationGate:
    def __init__(
        self,
        conn: sqlite3.Connection,
        observations: ObservationRegistry,
        programme: ProgrammeState,
        *,
        default_limit: int = DEFAULT_INVESTIGATION_LIMIT,
        limits: Optional[Mapping[str, int]] = None,
    ) -> None:
        self._conn = conn
        self._observations = observations
        self._programme = programme
        self._default_limit = default_limit
        self._limits = dict(limits or {})

    def investigations(self, project_id: str, work_id: str) -> tuple[sqlite3.Row, ...]:
        rows = self._conn.execute(
            """SELECT * FROM investigations WHERE project_id = ? AND work_id = ?
               ORDER BY claimed_ts, investigation_id""",
            (project_id, work_id),
        ).fetchall()
        return tuple(rows)

    def claim(
        self,
        project_id: str,
        work_id: str,
        kind: str,
        trigger_ref: str,
        claimed_by: str,
        *,
        as_of: Optional[object] = None,
    ) -> GateDecision:
        """Evaluate the gate, then either grant the claim or refuse it."""
        if kind not in OPERATIONAL_KINDS:
            raise ValueError(f"investigations are claimed with operational kinds only: {kind!r}")
        if not trigger_ref or not trigger_ref.strip():
            raise ValueError("trigger_ref is required")
        if not claimed_by or not claimed_by.strip():
            raise ValueError("claimed_by is required")
        item = self._conn.execute(
            "SELECT work_id, project_id FROM work_items WHERE work_id = ?", (work_id,)
        ).fetchone()
        if item is None:
            raise LookupError(f"work item not found: {work_id}")
        if item["project_id"] != project_id:
            raise LookupError(f"{work_id} is not a work item of project {project_id}")

        now = utc(as_of)
        ledger = self._programme.ledger(now)
        for code, reason, blocking in self._refusals(project_id, work_id, kind, trigger_ref, ledger, now):
            refusal = self._observations.record(
                project_id, kind, f"REFUSED {code}: {reason}", claimed_by,
                work_id=work_id, reference=trigger_ref,
            )
            return GateDecision(
                granted=False, code=code, reason=reason, project_id=project_id,
                work_id=work_id, kind=kind, blocking_observation_id=blocking,
                refusal_observation_id=refusal.observation_id,
            )

        count = len(self.investigations(project_id, work_id))
        investigation_id = f"inv-{work_id}-{count + 1}"
        self._conn.execute(
            """INSERT INTO investigations
               (investigation_id, project_id, work_id, kind, trigger_ref, claimed_by, claimed_ts)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (investigation_id, project_id, work_id, kind, trigger_ref, claimed_by,
             now.isoformat()),
        )
        self._conn.commit()
        return GateDecision(
            granted=True, code=GRANTED, reason="claim granted", project_id=project_id,
            work_id=work_id, kind=kind, investigation_id=investigation_id,
        )

    def _refusals(self, project_id, work_id, kind, trigger_ref, ledger, now):
        """Yield (code, reason, blocking_observation_id) for every rule that refuses."""
        open_same = [
            o for o in self._observations.query(project_id, kind, "open") if o.work_id == work_id
        ]
        if open_same:
            yield (
                "duplicate_open_observation",
                f"open observation {open_same[0].observation_id} of kind {kind} already "
                f"covers {work_id}",
                open_same[0].observation_id,
            )
            return

        item_observations = [o for o in self._observations.for_work_item(work_id)
                             if o.project_id == project_id]
        if item_observations:
            latest_observation = max(utc(o.recorded_ts) for o in item_observations)
            latest_evidence = self._latest_evidence_ts(work_id)
            if latest_evidence is None or latest_evidence <= latest_observation:
                yield ("no_new_evidence",
                       f"no evidence attached since {latest_observation.isoformat()}",
                       None)
                return

        if not self._trigger_holds(trigger_ref, project_id, work_id, ledger):
            yield ("trigger_invalid", f"trigger {trigger_ref} is not an open observation or "
                                      f"open exception for {work_id}", None)
            return

        limit = limit_for(project_id, self._default_limit, self._limits)
        claimed = len(self.investigations(project_id, work_id))
        if claimed >= limit:
            self._programme.raise_escalation(
                escalation_id=f"esc-{work_id}-reinvestigation",
                project_id=project_id,
                work_id=work_id,
                detail=(f"reinvestigation_limit: {claimed} investigations recorded for "
                        f"{work_id}, limit {limit}"),
                raised_by="pre-investigation-check",
            )
            yield ("reinvestigation_limit",
                   f"{claimed} investigations already claimed for {work_id} (limit {limit}); "
                   f"escalated to the Intent Owner",
                   None)

    def _latest_evidence_ts(self, work_id: str):
        row = self._conn.execute(
            """SELECT MAX(a.timestamp) AS ts FROM evidence_refs er
               JOIN audit_log a ON a.audit_id = er.audit_id
               WHERE er.work_id = ?""",
            (work_id,),
        ).fetchone()
        return utc(row["ts"]) if row and row["ts"] else None

    def _trigger_holds(self, trigger_ref, project_id, work_id, ledger) -> bool:
        observation = self._observations.get(trigger_ref)
        if observation is not None:
            return (observation.status == "open" and observation.project_id == project_id
                    and observation.work_id == work_id)
        return any(e.exception_id == trigger_ref and e.status.value == "open" for e in ledger)
