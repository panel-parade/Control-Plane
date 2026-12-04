from __future__ import annotations

from schema.db import SCHEMA_PATH, connect, initialize
from services.projects import ProjectRegistry


def test_lease_outcome_migration_preserves_existing_records(tmp_path):
    conn = connect(str(tmp_path / "legacy-leases.db"))
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    ProjectRegistry(conn).register("seek", "intent://seek", "/workspace/seek")
    conn.execute(
        "INSERT INTO work_items (work_id, project_id, state, done_criterion, created_ts, "
        "last_update_ts, item_type, work_type, reasoning_class, estimated_cost_ms) "
        "VALUES ('work-1', 'seek', 'Active', 'criterion', 'created', 'updated', "
        "'Execution', 'code', 'large', 1000)"
    )
    conn.execute("DROP TABLE reasoning_leases")
    conn.executescript(
        """
        CREATE TABLE reasoning_leases (
            lease_id TEXT PRIMARY KEY NOT NULL,
            project_id TEXT NOT NULL,
            work_id TEXT NOT NULL REFERENCES work_items (work_id),
            provider_id TEXT NOT NULL,
            budget_calls INTEGER NOT NULL,
            budget_ms INTEGER NOT NULL,
            used_calls INTEGER NOT NULL DEFAULT 0,
            used_ms INTEGER NOT NULL DEFAULT 0,
            granted_at TEXT NOT NULL,
            deadline TEXT NOT NULL,
            released_at TEXT,
            outcome TEXT CHECK (
                outcome IN ('completed', 'parked', 'over_budget', 'expired'))
        );
        INSERT INTO reasoning_leases VALUES (
            'lease-1', 'seek', 'work-1', 'atlas', 6, 600000, 2, 500,
            'grant-time', 'deadline-time', NULL, NULL
        );
        """
    )

    initialize(conn)

    row = conn.execute(
        "SELECT lease_id, used_calls, used_ms, outcome FROM reasoning_leases "
        "WHERE lease_id = 'lease-1'"
    ).fetchone()
    assert tuple(row) == ("lease-1", 2, 500, None)
    conn.execute(
        "UPDATE reasoning_leases SET released_at = 'release-time', outcome = 'blocked' "
        "WHERE lease_id = 'lease-1'"
    )
    assert conn.execute(
        "SELECT outcome FROM reasoning_leases WHERE lease_id = 'lease-1'"
    ).fetchone()[0] == "blocked"
    conn.close()
