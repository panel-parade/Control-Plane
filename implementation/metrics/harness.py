"""Metrics harness (ADR-006 §1.6): instrumented from the first run, not retrofitted.

One row per increment in ``increment_metrics`` (append-only). Aggregates are
queried, never stored. Token counts are byte-derived estimates unless a provider
reports real usage, and each row records which of the two it is.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

AGGREGATED = (
    "model_calls", "tokens_in", "tokens_out", "wall_clock_ms", "brief_bytes",
    "reattach_bytes", "investigations_attempted", "investigations_blocked", "lease_used",
    "accepted", "rejected",
)


@dataclass(frozen=True)
class Increment:
    increment_id: str
    run_id: str
    arm: str
    project_id: Optional[str] = None
    work_id: Optional[str] = None
    provider_id: Optional[str] = None
    model_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    token_measure: str = "estimated"
    wall_clock_ms: int = 0
    brief_bytes: int = 0
    reattach_bytes: int = 0
    investigations_attempted: int = 0
    investigations_blocked: int = 0
    lease_used: int = 0
    accepted: int = 0
    rejected: int = 0
    rejection_code: Optional[str] = None
    recorded_ts: str = ""


def estimate_tokens(text: str) -> int:
    """Byte-derived token estimate used when no provider usage is available."""
    return max(len(text.encode("utf-8")) // 4, 0)


class MetricsHarness:
    def __init__(self, conn: sqlite3.Connection, run_id: str, arm: str) -> None:
        if not run_id or not arm:
            raise ValueError("run_id and arm are required")
        self._conn = conn
        self.run_id = run_id
        self.arm = arm

    def record(self, *, project_id: Optional[str] = None, work_id: Optional[str] = None,
               recorded_ts: Optional[str] = None, **metrics) -> Increment:
        known = {f.name for f in fields(Increment)} - {"increment_id", "run_id", "arm",
                                                       "recorded_ts"}
        unknown = set(metrics) - known
        if unknown:
            raise ValueError(f"unknown metric(s): {', '.join(sorted(unknown))}")
        seq = self._conn.execute(
            "SELECT COUNT(*) FROM increment_metrics WHERE run_id = ? AND arm = ?",
            (self.run_id, self.arm),
        ).fetchone()[0] + 1
        increment = Increment(
            increment_id=f"{self.run_id}-{self.arm}-{seq:03d}",
            run_id=self.run_id, arm=self.arm,
            project_id=project_id, work_id=work_id,
            recorded_ts=recorded_ts or datetime.now(timezone.utc).isoformat(),
            **metrics,
        )
        payload = asdict(increment)
        columns = ", ".join(payload)
        placeholders = ", ".join("?" * len(payload))
        self._conn.execute(
            f"INSERT INTO increment_metrics ({columns}) VALUES ({placeholders})",
            tuple(payload.values()),
        )
        self._conn.commit()
        return increment

    def increments(self) -> tuple[sqlite3.Row, ...]:
        return self._conn.execute(
            """SELECT * FROM increment_metrics WHERE run_id = ? AND arm = ?
               ORDER BY increment_id""",
            (self.run_id, self.arm),
        ).fetchall()

    def aggregate(self, project_id: Optional[str] = None) -> dict:
        where, params = "WHERE run_id = ? AND arm = ?", [self.run_id, self.arm]
        if project_id:
            where += " AND project_id = ?"
            params.append(project_id)
        sums = ", ".join(f"COALESCE(SUM({column}), 0)" for column in AGGREGATED)
        row = self._conn.execute(
            f"""SELECT COUNT(*) AS increments, {sums} FROM increment_metrics {where}""",
            params,
        ).fetchone()
        aggregate = dict(zip(("increments", *AGGREGATED), tuple(row)))
        aggregate["run_id"] = self.run_id
        aggregate["arm"] = self.arm
        aggregate["scope"] = project_id or "programme"
        aggregate["refusals"] = dict(self._conn.execute(
            f"""SELECT rejection_code, COUNT(*) FROM increment_metrics
                {where} AND rejection_code IS NOT NULL
                GROUP BY rejection_code""",
            params,
        ).fetchall())
        return aggregate

    def write_jsonl(self, path: Path) -> int:
        rows = self.increments()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(dict(r), sort_keys=True) + "\n" for r in rows),
                        encoding="utf-8", newline="\n")
        return len(rows)
