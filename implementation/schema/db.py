"""SQLite connection and schema initialisation for the Work Register."""

import os
import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# ADR-006 §6: the spike runs against one on-disk programme database. Never :memory:.
PROGRAMME_DB_ENV = "CONTROL_PLANE_DB"
DEFAULT_PROGRAMME_DB = Path(__file__).resolve().parents[2] / "state" / "control-plane.db"


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path, isolation_level=None)  # explicit transactions only
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def programme_db_path(path: str | None = None) -> Path:
    """Resolve the on-disk programme database path: argument, CONTROL_PLANE_DB, or default."""
    resolved = Path(path or os.environ.get(PROGRAMME_DB_ENV) or DEFAULT_PROGRAMME_DB)
    if not str(resolved).strip() or not resolved.suffix:
        raise ValueError(f"{resolved!r} is not a usable database file path")
    return resolved


def open_programme_db(path: str | None = None) -> sqlite3.Connection:
    """Open (creating if needed) the on-disk programme database. ``:memory:`` is rejected."""
    resolved = programme_db_path(path)
    if str(resolved) == ":memory:":
        raise ValueError("the programme database must be an on-disk file (ADR-006 §6)")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(str(resolved))
    initialize(conn)
    return conn


def initialize(conn: sqlite3.Connection) -> None:
    _add_missing_columns(conn)
    _rebuild_evidence_refs_with_project_id(conn)
    _rebuild_reasoning_leases_with_failure_outcomes(conn)
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    """Migrate a pre-ADR-006 work_items table.

    Legacy rows keep item_type NULL (flagged, not inferred) and get declared-column defaults.
    """
    if not _columns(conn, "work_items"):
        return
    columns = _columns(conn, "work_items")
    if "item_type" not in columns:
        conn.execute(
            """ALTER TABLE work_items ADD COLUMN item_type TEXT CHECK (item_type IN (
                   'Decision', 'Validation', 'Execution', 'Observation', 'Exception'))""")
    for name, ddl in (
        ("work_type", """work_type TEXT CHECK (work_type IN (
            'code', 'document', 'verification', 'investigation', 'decision'))"""),
        ("reasoning_class", """reasoning_class TEXT CHECK (reasoning_class IN (
            'deterministic', 'small', 'large'))"""),
        ("estimated_cost_ms", "estimated_cost_ms INTEGER NOT NULL DEFAULT 0"),
    ):
        if name not in columns:
            conn.execute(f"ALTER TABLE work_items ADD COLUMN {ddl}")


def _rebuild_evidence_refs_with_project_id(conn: sqlite3.Connection) -> None:
    """Add the NOT NULL project_id to a pre-ADR-006 evidence_refs table, backfilled per work item."""
    if "evidence_refs" not in _columns(conn, "evidence_refs"):
        return
    if "project_id" in _columns(conn, "evidence_refs"):
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            """
            BEGIN IMMEDIATE;
            CREATE TABLE evidence_refs_new (
                work_id     TEXT NOT NULL REFERENCES work_items (work_id),
                project_id  TEXT NOT NULL CHECK (length(project_id) > 0),
                seq         INTEGER NOT NULL CHECK (seq >= 1),
                audit_id    INTEGER NOT NULL REFERENCES audit_log (audit_id),
                evidence_id TEXT NOT NULL CHECK (length(trim(evidence_id)) > 0),
                PRIMARY KEY (work_id, seq)
            );
            INSERT INTO evidence_refs_new (work_id, project_id, seq, audit_id, evidence_id)
                SELECT e.work_id, w.project_id, e.seq, e.audit_id, e.evidence_id
                FROM evidence_refs e JOIN work_items w ON w.work_id = e.work_id;
            DROP TABLE evidence_refs;
            ALTER TABLE evidence_refs_new RENAME TO evidence_refs;
            COMMIT;
            """
        )
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _rebuild_reasoning_leases_with_failure_outcomes(conn: sqlite3.Connection) -> None:
    """Extend the persisted lease outcome check without losing existing lease records."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'reasoning_leases'"
    ).fetchone()
    if row is None:
        return
    table_sql = row[0] or ""
    if "'blocked'" in table_sql and "'failed'" in table_sql:
        return
    if not all(f"'{outcome}'" in table_sql for outcome in (
        "completed", "parked", "over_budget", "expired",
    )):
        raise RuntimeError("unsupported reasoning_leases schema; cannot migrate outcome vocabulary")

    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.executescript(
            """
            BEGIN IMMEDIATE;
            CREATE TABLE reasoning_leases_new (
                lease_id     TEXT PRIMARY KEY NOT NULL CHECK (length(lease_id) > 0),
                project_id   TEXT NOT NULL CHECK (length(project_id) > 0),
                work_id      TEXT NOT NULL REFERENCES work_items (work_id),
                provider_id  TEXT NOT NULL CHECK (length(trim(provider_id)) > 0),
                budget_calls INTEGER NOT NULL CHECK (budget_calls >= 0),
                budget_ms    INTEGER NOT NULL CHECK (budget_ms >= 0),
                used_calls   INTEGER NOT NULL DEFAULT 0 CHECK (used_calls >= 0),
                used_ms      INTEGER NOT NULL DEFAULT 0 CHECK (used_ms >= 0),
                granted_at   TEXT NOT NULL,
                deadline     TEXT NOT NULL,
                released_at  TEXT,
                outcome      TEXT CHECK (outcome IN (
                    'completed', 'parked', 'over_budget', 'expired', 'blocked', 'failed'))
            );
            INSERT INTO reasoning_leases_new (
                lease_id, project_id, work_id, provider_id, budget_calls, budget_ms,
                used_calls, used_ms, granted_at, deadline, released_at, outcome
            )
                SELECT lease_id, project_id, work_id, provider_id, budget_calls, budget_ms,
                    used_calls, used_ms, granted_at, deadline, released_at, outcome
                FROM reasoning_leases;
            DROP TABLE reasoning_leases;
            ALTER TABLE reasoning_leases_new RENAME TO reasoning_leases;
            COMMIT;
            """
        )
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
