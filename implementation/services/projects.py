"""Project Registry (ADR-006 §1.1): projects, parking and reasoning budget accounting.

The Project Registry is the only place ``projects`` is written. Status here is the
project's registration status (active/parked/complete/archived); it is not the
derived status (ADR-003), which stays computed by status/derive.py.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional

from services.register import utc_now

PROJECT_STATUSES = ("active", "parked", "complete", "archived")


@dataclass(frozen=True)
class Project:
    project_id: str
    intent_ref: str
    repo_path: str
    status: str
    created_at: str
    last_attested_at: Optional[str]
    reasoning_budget_calls: int
    reasoning_budget_ms: int


def _row_to_project(row: sqlite3.Row) -> Project:
    return Project(**{key: row[key] for key in row.keys()})


class ProjectRegistry:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def register(
        self,
        project_id: str,
        intent_ref: str,
        repo_path: str,
        *,
        created_at: Optional[str] = None,
    ) -> Project:
        if not project_id or not project_id.strip():
            raise ValueError("project_id is required")
        if not intent_ref or not intent_ref.strip():
            raise ValueError("intent_ref is required")
        if not repo_path or not repo_path.strip():
            raise ValueError("repo_path is required")
        now = created_at or utc_now()
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            self._conn.execute(
                """INSERT INTO projects
                   (project_id, intent_ref, repo_path, status, created_at,
                    last_attested_at, reasoning_budget_calls, reasoning_budget_ms)
                   VALUES (?, ?, ?, 'active', ?, NULL, 0, 0)""",
                (project_id, intent_ref, repo_path, now),
            )
            self._conn.execute("COMMIT")
        except Exception:
            self._conn.execute("ROLLBACK")
            raise
        return self.get(project_id)

    def get(self, project_id: str) -> Optional[Project]:
        row = self._conn.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,)
        ).fetchone()
        return _row_to_project(row) if row is not None else None

    def list(self, status: Optional[str] = None) -> tuple[Project, ...]:
        if status is not None and status not in PROJECT_STATUSES:
            raise ValueError(f"unknown project status: {status!r}")
        where = "WHERE status = ?" if status else ""
        params = (status,) if status else ()
        rows = self._conn.execute(
            f"SELECT * FROM projects {where} ORDER BY project_id", params
        ).fetchall()
        return tuple(_row_to_project(r) for r in rows)

    def attest(self, project_id: str, *, at: Optional[str] = None) -> Project:
        """Record that the Intent Owner looked at this project (attestation)."""
        self._require(project_id)
        self._conn.execute(
            "UPDATE projects SET last_attested_at = ? WHERE project_id = ?",
            (at or utc_now(), project_id),
        )
        self._conn.commit()
        return self.get(project_id)

    def set_status(self, project_id: str, status: str) -> Project:
        if status not in PROJECT_STATUSES:
            raise ValueError(f"unknown project status: {status!r}")
        self._require(project_id)
        self._conn.execute(
            "UPDATE projects SET status = ? WHERE project_id = ?", (status, project_id)
        )
        self._conn.commit()
        return self.get(project_id)

    def park(self, project_id: str) -> Project:
        return self.set_status(project_id, "parked")

    def spent(self, project_id: str, calls: int, ms: int) -> Project:
        """Cumulative reasoning budget consumed by this project (released leases)."""
        self._require(project_id)
        if calls < 0 or ms < 0:
            raise ValueError("budget increments must be non-negative")
        self._conn.execute(
            """UPDATE projects
               SET reasoning_budget_calls = reasoning_budget_calls + ?,
                   reasoning_budget_ms = reasoning_budget_ms + ?
               WHERE project_id = ?""",
            (calls, ms, project_id),
        )
        self._conn.commit()
        return self.get(project_id)

    def _require(self, project_id: str) -> None:
        if self.get(project_id) is None:
            raise LookupError(f"project not found: {project_id}")
