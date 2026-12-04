"""Reasoning Leases (ADR-006 §1.3): one coding slot, deterministic grant order.

Grant order is derived status RED, then AMBER, then GREEN; within a class the
oldest outstanding work_id. No scoring model. Only ``reasoning_class='large'``
items are eligible. Over-budget projects are parked and escalated as a
PROGRESS_GAP exception for Intent Owner attention.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from exceptions import ExceptionType
from services.projects import ProjectRegistry
from services.programme import ProgrammeState, utc
from status.derive import Status

DEFAULT_LEASE_CALLS = 6
DEFAULT_LEASE_MS = 120_000
OUTCOMES = ("completed", "parked", "over_budget", "expired", "blocked", "failed")
# Contract order: RED, then AMBER, then GREEN. COMPLETE projects have no outstanding work.
_GRANT_ORDER = {Status.RED: 0, Status.AMBER: 1, Status.GREEN: 2, Status.COMPLETE: 3}
_ELIGIBLE_STATES = ("Assigned", "Active")


@dataclass(frozen=True)
class Lease:
    lease_id: str
    project_id: str
    work_id: str
    provider_id: str
    budget_calls: int
    budget_ms: int
    used_calls: int
    used_ms: int
    granted_at: str
    deadline: str
    released_at: Optional[str]
    outcome: Optional[str]


class LeaseConflict(RuntimeError):
    """LEASE_ACTIVE: the slot is already occupied."""

    code = "LEASE_ACTIVE"


class LeaseNotFound(LookupError):
    code = "NOT_FOUND"


def _row_to_lease(row: sqlite3.Row) -> Lease:
    return Lease(**{key: row[key] for key in row.keys()})


class ReasoningLeases:
    def __init__(
        self,
        conn: sqlite3.Connection,
        projects: ProjectRegistry,
        programme: ProgrammeState,
    ) -> None:
        self._conn = conn
        self._projects = projects
        self._programme = programme

    def get(self, lease_id: str) -> Optional[Lease]:
        row = self._conn.execute(
            "SELECT * FROM reasoning_leases WHERE lease_id = ?", (lease_id,)
        ).fetchone()
        return _row_to_lease(row) if row is not None else None

    def active(self) -> Optional[Lease]:
        row = self._conn.execute(
            "SELECT * FROM reasoning_leases WHERE released_at IS NULL").fetchone()
        return _row_to_lease(row) if row is not None else None

    def history(self, project_id: Optional[str] = None) -> tuple[Lease, ...]:
        where, params = ("WHERE project_id = ?", (project_id,)) if project_id else ("", ())
        rows = self._conn.execute(
            f"SELECT * FROM reasoning_leases {where} ORDER BY granted_at, lease_id", params
        ).fetchall()
        return tuple(_row_to_lease(r) for r in rows)

    def candidates(self, as_of: Optional[object] = None) -> tuple[sqlite3.Row, ...]:
        """Slot-eligible items in contract grant order (deterministic, no scoring).

        An item that already holds or held a lease is not re-offered: a lease is a
        one-shot allowance, and re-eligibility is a state change on the item, not a
        property of the slot.
        """
        ledger = self._programme.ledger(as_of)
        status_by_project = {
            project.project_id: self._programme.project_status(project.project_id, as_of, ledger)
            for project in self._projects.list("active")
        }
        rows = self._conn.execute(
            f"""SELECT * FROM work_items
                WHERE reasoning_class = 'large'
                  AND state IN ({', '.join('?' * len(_ELIGIBLE_STATES))})
                  AND NOT EXISTS (
                      SELECT 1 FROM reasoning_leases l WHERE l.work_id = work_items.work_id)
                ORDER BY created_ts, work_id""",
            _ELIGIBLE_STATES,
        ).fetchall()
        eligible = [r for r in rows if r["project_id"] in status_by_project]
        eligible.sort(key=lambda r: (
            _GRANT_ORDER.get(status_by_project[r["project_id"]].status, 9),
            r["created_ts"],
            r["work_id"],
        ))
        return tuple(eligible)

    def grant(
        self,
        *,
        provider_id: str,
        as_of: Optional[object] = None,
        budget_calls: Optional[int] = None,
        budget_ms: Optional[int] = None,
    ) -> Lease:
        """Grant the single slot to the first candidate in contract order."""
        if not provider_id or not provider_id.strip():
            raise ValueError("provider_id is required")
        now = utc(as_of)
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            if self.active() is not None:
                raise LeaseConflict("one active reasoning lease at a time")
            candidates = self.candidates(now)
            if not candidates:
                raise LookupError("no slot-eligible work")
            item = candidates[0]
            budget_ms = budget_ms or max(item["estimated_cost_ms"] or DEFAULT_LEASE_MS, 1)
            budget_calls = budget_calls or DEFAULT_LEASE_CALLS
            prior = self._conn.execute(
                "SELECT COUNT(*) FROM reasoning_leases WHERE work_id = ?",
                (item["work_id"],),
            ).fetchone()[0]
            lease_id = f"lease-{item['work_id']}-{prior + 1}"
            deadline = (now + timedelta(milliseconds=budget_ms)).isoformat()
            self._conn.execute(
                """INSERT INTO reasoning_leases
                   (lease_id, project_id, work_id, provider_id, budget_calls, budget_ms,
                    used_calls, used_ms, granted_at, deadline, released_at, outcome)
                   VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, NULL, NULL)""",
                (lease_id, item["project_id"], item["work_id"], provider_id,
                 budget_calls, budget_ms, now.isoformat(), deadline),
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return self.get(lease_id)

    def accrue(self, lease_id: str, *, calls: int = 0, ms: int = 0) -> Lease:
        """Record slot usage. Crossing the budget parks the project and closes the lease."""
        lease = self.get(lease_id)
        if lease is None:
            raise LeaseNotFound(lease_id)
        if lease.released_at is not None:
            raise ValueError(f"lease already released: {lease_id}")
        used_calls = lease.used_calls + max(calls, 0)
        used_ms = lease.used_ms + max(ms, 0)
        self._conn.execute(
            "UPDATE reasoning_leases SET used_calls = ?, used_ms = ? WHERE lease_id = ?",
            (used_calls, used_ms, lease_id),
        )
        self._conn.commit()
        self._projects.spent(lease.project_id, max(calls, 0), max(ms, 0))
        over = used_calls > lease.budget_calls or used_ms > lease.budget_ms
        if over:
            self._programme.raise_escalation(
                escalation_id=f"esc-{lease_id}-over-budget",
                project_id=lease.project_id,
                work_id=lease.work_id,
                detail=(f"over_budget on {lease_id}: calls {used_calls}/{lease.budget_calls}, "
                        f"ms {used_ms}/{lease.budget_ms}"),
                raised_by=lease.provider_id,
                exception_type=ExceptionType.PROGRESS_GAP,
            )
            self._projects.park(lease.project_id)
            return self.release(lease_id, "over_budget")
        return self.get(lease_id)

    def release(
        self,
        lease_id: str,
        outcome: str,
        *,
        as_of: Optional[object] = None,
    ) -> Lease:
        if outcome not in OUTCOMES:
            raise ValueError(f"unknown lease outcome: {outcome!r}")
        lease = self.get(lease_id)
        if lease is None:
            raise LeaseNotFound(lease_id)
        if lease.released_at is not None:
            raise ValueError(f"lease already released: {lease_id}")
        now = utc(as_of).isoformat()
        self._conn.execute(
            "UPDATE reasoning_leases SET released_at = ?, outcome = ? WHERE lease_id = ?",
            (now, outcome, lease_id),
        )
        self._conn.commit()
        return self.get(lease_id)

    def expire_stale(self, as_of: Optional[object] = None) -> tuple[Lease, ...]:
        """Release active leases whose deadline has passed (outcome 'expired')."""
        now = utc(as_of)
        expired = [
            lease for lease in self.history()
            if lease.released_at is None and utc(lease.deadline) <= now
        ]
        return tuple(self.release(lease.lease_id, "expired", as_of=now) for lease in expired)
