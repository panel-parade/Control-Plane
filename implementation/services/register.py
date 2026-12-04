"""Work Register: create, assign and read-only query of work items.

Only the state machine (state_machine.py) may change ``state``.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from services.item_types import validate_item_type

STATES = ("Assigned", "Active", "Blocked", "Claimed Complete", "Complete", "Archived")

# ADR-006 §1.2. Declared on the work item; only 'large' may enter the coding slot.
WORK_TYPES = ("code", "document", "verification", "investigation", "decision")
REASONING_CLASSES = ("deterministic", "small", "large")
SLOT_ELIGIBLE_CLASS = "large"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_declared(
    work_type: Optional[str],
    reasoning_class: Optional[str],
    estimated_cost_ms: int,
) -> None:
    """Vocabulary checks for ADR-006 §1.2 declarations (VALUE_MISMATCH codes)."""
    if work_type is not None and work_type not in WORK_TYPES:
        raise ValueError(f"work_type invalid: {work_type!r} (expected one of {WORK_TYPES})")
    if reasoning_class is not None and reasoning_class not in REASONING_CLASSES:
        raise ValueError(
            f"reasoning_class invalid: {reasoning_class!r} (expected one of {REASONING_CLASSES})")
    if int(estimated_cost_ms) < 0:
        raise ValueError("estimated_cost_ms must be >= 0")


@dataclass(frozen=True)
class WorkItem:
    work_id: str
    project_id: str
    assigned_to: Optional[str]
    state: str
    done_criterion: str
    evidence_refs: tuple[str, ...]  # ordered list of evidence records, may be empty
    block_reason: Optional[str]
    required: bool
    created_ts: str
    last_update_ts: str
    item_type: Optional[str] = None  # None only for legacy rows not yet backfilled
    work_type: Optional[str] = None
    reasoning_class: Optional[str] = None
    estimated_cost_ms: int = 0


def _row_to_item(row: sqlite3.Row, evidence_refs: tuple[str, ...]) -> WorkItem:
    return WorkItem(
        work_id=row["work_id"],
        project_id=row["project_id"],
        assigned_to=row["assigned_to"],
        state=row["state"],
        done_criterion=row["done_criterion"],
        evidence_refs=evidence_refs,
        block_reason=row["block_reason"],
        required=bool(row["required"]),
        created_ts=row["created_ts"],
        last_update_ts=row["last_update_ts"],
        item_type=row["item_type"],
        work_type=row["work_type"],
        reasoning_class=row["reasoning_class"],
        estimated_cost_ms=row["estimated_cost_ms"],
    )


class Register:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create(
        self,
        work_id: str,
        project_id: str,
        done_criterion: str,
        actor: str,
        assigned_to: Optional[str] = None,
        required: bool = False,
        *,
        item_type: Optional[str],
        work_type: Optional[str] = None,
        reasoning_class: Optional[str] = None,
        estimated_cost_ms: int = 0,
    ) -> WorkItem:
        """Create a work item in state ``Assigned`` with one ``CREATE`` audit entry.

        ``item_type`` is mandatory; a missing or invalid type raises ValueError (TYPE_MISSING / TYPE_INVALID).
        ``work_type`` and ``reasoning_class`` (ADR-006 §1.2) are optional at creation and may be declared
        later with ``declare``; ``estimated_cost_ms`` defaults to 0.
        """
        if not work_id or not work_id.strip():
            raise ValueError("work_id is required")
        if not project_id or not project_id.strip():
            raise ValueError("project_id is required")
        if not done_criterion or not done_criterion.strip():
            raise ValueError("done_criterion must be non-empty")
        validate_item_type(item_type)
        _validate_declared(work_type, reasoning_class, estimated_cost_ms)
        now = utc_now()
        conn = self._conn
        conn.execute("BEGIN IMMEDIATE")
        try:
            project = conn.execute(
                "SELECT 1 FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
            if project is None:
                raise ValueError(f"project is not registered: {project_id}")
            conn.execute(
                """INSERT INTO work_items
                   (work_id, project_id, assigned_to, state, done_criterion,
                    block_reason, required, created_ts, last_update_ts, item_type,
                    work_type, reasoning_class, estimated_cost_ms)
                   VALUES (?, ?, ?, 'Assigned', ?, NULL, ?, ?, ?, ?, ?, ?, ?)""",
                (work_id, project_id, assigned_to, done_criterion, int(required), now, now,
                 item_type, work_type, reasoning_class, int(estimated_cost_ms)),
            )
            conn.execute(
                """INSERT INTO audit_log
                   (work_id, event_type, old_state, new_state, actor, timestamp)
                   VALUES (?, 'CREATE', NULL, 'Assigned', ?, ?)""",
                (work_id, actor, now),
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        return self.get(work_id)

    def set_item_type(self, work_id: str, item_type: str) -> WorkItem:
        """Backfill the type of a legacy item whose type is NULL. Recorded types are immutable (trigger)."""
        validate_item_type(item_type)
        item = self.get(work_id)
        if item is None:
            raise KeyError(work_id)
        if item.item_type is not None:
            raise ValueError(f"item_type already recorded as {item.item_type!r}")
        self._conn.execute(
            "UPDATE work_items SET item_type = ? WHERE work_id = ? AND item_type IS NULL",
            (item_type, work_id),
        )
        return self.get(work_id)

    def untyped(self) -> list[WorkItem]:
        """Read-only flag: items with no recorded type (legacy rows awaiting backfill)."""
        rows = self._conn.execute(
            "SELECT * FROM work_items WHERE item_type IS NULL ORDER BY work_id").fetchall()
        return [_row_to_item(r, self._load_refs(r["work_id"])) for r in rows]

    def declare(
        self,
        work_id: str,
        *,
        work_type: Optional[str] = None,
        reasoning_class: Optional[str] = None,
        estimated_cost_ms: Optional[int] = None,
    ) -> WorkItem:
        """Declare the ADR-006 §1.2 fields. Each declaration is immutable once recorded."""
        item = self.get(work_id)
        if item is None:
            raise KeyError(work_id)
        _validate_declared(work_type, reasoning_class, estimated_cost_ms or 0)
        updates = {
            "work_type": work_type if item.work_type is None else None,
            "reasoning_class": reasoning_class if item.reasoning_class is None else None,
            "estimated_cost_ms": (
                estimated_cost_ms if item.estimated_cost_ms == 0 else None),
        }
        for column, value in updates.items():
            if value is not None:
                self._conn.execute(
                    f"UPDATE work_items SET {column} = ? WHERE work_id = ?", (value, work_id))
        return self.get(work_id)

    def assign(self, work_id: str, assigned_to: Optional[str], actor: str) -> WorkItem:
        """Set the owner (or clear it, creating an Ownership Gap) with an ``ASSIGNMENT`` audit entry."""
        conn = self._conn
        now = utc_now()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute(
                "SELECT state FROM work_items WHERE work_id = ?", (work_id,)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise KeyError(work_id)
            conn.execute(
                "UPDATE work_items SET assigned_to = ?, last_update_ts = ? WHERE work_id = ?",
                (assigned_to, now, work_id),
            )
            conn.execute(
                """INSERT INTO audit_log
                   (work_id, event_type, old_state, new_state, actor, timestamp)
                   VALUES (?, 'ASSIGNMENT', ?, ?, ?, ?)""",
                (work_id, row["state"], row["state"], actor, now),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return self.get(work_id)

    def _load_refs(self, work_id: str) -> tuple[str, ...]:
        rows = self._conn.execute(
            "SELECT evidence_id FROM evidence_refs WHERE work_id = ? ORDER BY seq", (work_id,)
        ).fetchall()
        return tuple(r["evidence_id"] for r in rows)

    def get(self, work_id: str) -> Optional[WorkItem]:
        row = self._conn.execute(
            "SELECT * FROM work_items WHERE work_id = ?", (work_id,)
        ).fetchone()
        return _row_to_item(row, self._load_refs(work_id)) if row else None

    def query(
        self,
        *,
        work_id: Optional[str] = None,
        assigned_to: Optional[str] = None,
        state: Optional[str] = None,
        project_id: Optional[str] = None,
        last_update_ts_from: Optional[str] = None,
        last_update_ts_to: Optional[str] = None,
        work_type: Optional[str] = None,
        reasoning_class: Optional[str] = None,
    ) -> list[WorkItem]:
        """Read-only, side-effect-free query. Results ordered by work_id."""
        clauses: list[str] = []
        params: list[object] = []
        for column, value in (
            ("work_id", work_id),
            ("assigned_to", assigned_to),
            ("state", state),
            ("project_id", project_id),
            ("work_type", work_type),
            ("reasoning_class", reasoning_class),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        if last_update_ts_from is not None:
            clauses.append("last_update_ts >= ?")
            params.append(last_update_ts_from)
        if last_update_ts_to is not None:
            clauses.append("last_update_ts <= ?")
            params.append(last_update_ts_to)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM work_items{where} ORDER BY work_id", params
        ).fetchall()
        return [_row_to_item(r, self._load_refs(r["work_id"])) for r in rows]

    def audit_entries(self, work_id: str) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM audit_log WHERE work_id = ? ORDER BY audit_id", (work_id,)
        ).fetchall()
