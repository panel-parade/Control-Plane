"""Schema guards for the spike tables, and proof the pre-existing guards still hold.

These are deliberate raw-SQL writes: the point is that the database itself refuses what the
services refuse (ADR-006 §5), including a second active lease, a rewritten lease, a deleted
measurement and a direct ``state`` write.
"""

from __future__ import annotations

import sqlite3

import pytest

ITEM = (
    "INSERT INTO work_items (work_id, project_id, state, done_criterion, created_ts, "
    "last_update_ts, work_type, reasoning_class, estimated_cost_ms) "
    "VALUES (?, ?, 'Assigned', ?, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', "
    "?, ?, ?)"
)

LEASE = (
    "INSERT INTO reasoning_leases (lease_id, project_id, work_id, provider_id, "
    "budget_calls, budget_ms, granted_at, deadline) "
    "VALUES (?, ?, ?, 'provider', 6, 120000, '2026-01-01T00:00:00+00:00', "
    "'2026-01-01T00:02:00+00:00')"
)


def _item(conn, work_id="gi-1", project_id="seek"):
    _project(conn, project_id)
    conn.execute(ITEM, (work_id, project_id, f"done criterion for {work_id}", "code", "large", 1000))
    conn.commit()


def _project(conn, project_id="seek"):
    conn.execute(
        "INSERT OR IGNORE INTO projects (project_id, intent_ref, repo_path, created_at) "
        "VALUES (?, 'intent://x', 'C:/repos/x', '2026-01-01T00:00:00+00:00')",
        (project_id,),
    )
    conn.commit()


def _reject(conn, sql, params=(), *, match=""):
    with pytest.raises(sqlite3.IntegrityError, match=match):
        conn.execute(sql, params)
        conn.commit()
    conn.rollback()


def test_every_register_record_carries_a_project_id(conn):
    _project(conn)
    _reject(conn, "INSERT INTO work_items (work_id, state, done_criterion, created_ts, "
                  "last_update_ts) VALUES ('no-proj', 'Assigned', 'x', 't', 't')", match="NOT NULL")
    _item(conn)
    got = conn.execute("SELECT project_id FROM work_items WHERE work_id = 'gi-1'").fetchone()[0]
    assert got == "seek"
    _reject(conn, "INSERT INTO observations (observation_id, kind, detail, recorded_by, "
                  "recorded_ts) VALUES ('o-1', 'spec_gap', 'd', 'atlas', 't')", match="NOT NULL")
    _reject(conn, "INSERT INTO evidence_refs (work_id, seq, audit_id, evidence_id) "
                  "VALUES ('gi-1', 1, 1, 'ev-1')", match="NOT NULL")
    _reject(conn, "INSERT INTO reasoning_leases (lease_id, project_id, work_id, provider_id, "
                  "budget_calls, budget_ms, granted_at, deadline) "
                  "VALUES ('l-1', 'seek', 'gi-1', NULL, 6, 1, 't', 't')", match="NOT NULL")


def test_work_type_and_reasoning_class_are_declared_enums(conn):
    _project(conn)
    _reject(conn, ITEM, ("gi-2", "seek", "c", "shipping", "large", 1000), match="CHECK")
    _reject(conn, ITEM, ("gi-3", "seek", "c", "code", "large-ish", 1000), match="CHECK")
    _reject(conn, ITEM, ("gi-4", "seek", "c", "code", "small", -1), match="CHECK")
    _item(conn, "gi-5")
    row = conn.execute("SELECT work_type, reasoning_class, estimated_cost_ms FROM work_items "
                       "WHERE work_id = 'gi-5'").fetchone()
    assert tuple(row) == ("code", "large", 1000)
    # Undeclared is allowed for legacy rows, and the cost default is zero.
    conn.execute("INSERT INTO work_items (work_id, project_id, state, done_criterion, created_ts, "
                 "last_update_ts) VALUES ('gi-6', 'seek', 'Assigned', 'x', 't', 't')")
    conn.commit()
    cost = conn.execute("SELECT estimated_cost_ms FROM work_items WHERE work_id = 'gi-6'").fetchone()[0]
    assert cost == 0


def test_project_registry_columns_and_no_delete(conn):
    _reject(conn, "INSERT INTO projects (project_id, repo_path, created_at) VALUES ('p', 'r', 't')",
            match="NOT NULL")
    _reject(conn, "INSERT INTO projects (project_id, intent_ref, repo_path, created_at) "
                  "VALUES ('p', '  ', 'r', 't')", match="CHECK")
    _reject(conn, "INSERT INTO projects (project_id, intent_ref, repo_path, status, created_at) "
                  "VALUES ('p', 'i', 'r', 'paused', 't')", match="CHECK")
    _reject(conn, "INSERT INTO projects (project_id, intent_ref, repo_path, created_at, "
                  "reasoning_budget_calls) VALUES ('p', 'i', 'r', 't', -1)", match="CHECK")
    _project(conn, "seek")
    status = conn.execute("SELECT status FROM projects WHERE project_id = 'seek'").fetchone()[0]
    assert status == "active"
    conn.execute("UPDATE projects SET status = 'parked' WHERE project_id = 'seek'")
    conn.commit()
    _reject(conn, "DELETE FROM projects WHERE project_id = 'seek'", match="cannot be deleted")


def test_only_one_active_reasoning_lease_programme_wide(conn):
    _project(conn, "seek")
    _project(conn, "sage")
    _item(conn, "gi-1", "seek")
    _item(conn, "gi-2", "sage")
    conn.execute(LEASE, ("l-1", "seek", "gi-1"))
    conn.commit()
    # A second active lease for another project is refused by the trigger, not only by Python.
    _reject(conn, LEASE, ("l-2", "sage", "gi-2"), match="one active reasoning lease at a time")
    conn.execute("UPDATE reasoning_leases SET released_at = '2026-01-01T00:01:00+00:00', "
                 "outcome = 'completed' WHERE lease_id = 'l-1'")
    conn.commit()
    conn.execute(LEASE, ("l-2", "sage", "gi-2"))
    conn.commit()
    active = conn.execute(
        "SELECT COUNT(*) FROM reasoning_leases WHERE released_at IS NULL").fetchone()[0]
    assert active == 1
    # A released lease cannot be reopened into the slot (either guard may report it first).
    _reject(conn, "UPDATE reasoning_leases SET released_at = NULL WHERE lease_id = 'l-1'",
            match="one active reasoning lease|only usage accrual and release")
    assert conn.execute(
        "SELECT COUNT(*) FROM reasoning_leases WHERE released_at IS NULL").fetchone()[0] == 1


def test_project_work_lease_and_evidence_ownership_must_match(conn):
    _project(conn, "seek")
    _project(conn, "sage")
    _item(conn, "owned", "seek")

    _reject(conn, ITEM, ("orphan", "unknown", "done", "code", "large", 1),
            match="work item project is not registered")
    _reject(conn, LEASE, ("wrong-project", "sage", "owned"),
            match="lease ownership must match its work item")
    _reject(
        conn,
        "UPDATE work_items SET project_id = 'sage' WHERE work_id = 'owned'",
        match="work item project ownership is immutable",
    )

    conn.execute(
        "INSERT INTO audit_log (work_id, event_type, old_state, new_state, actor, timestamp) "
        "VALUES ('owned', 'TRANSITION', 'Assigned', 'Active', 'worker', 't')"
    )
    audit_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _reject(
        conn,
        "INSERT INTO evidence_refs (work_id, project_id, seq, audit_id, evidence_id) "
        "VALUES ('owned', 'sage', 1, ?, 'evidence')",
        (audit_id,),
        match="evidence ownership must match its work item and audit",
    )
    conn.execute(
        "INSERT INTO observations (observation_id, project_id, work_id, kind, detail, "
        "recorded_by, recorded_ts) VALUES ('cross-project-observation', 'sage', 'owned', "
        "'spec_gap', 'cross-project reference', 'tester', 't')"
    )
    conn.commit()
    assert tuple(conn.execute(
        "SELECT project_id, work_id FROM observations "
        "WHERE observation_id = 'cross-project-observation'"
    ).fetchone()) == ("sage", "owned")
    _reject(
        conn,
        "INSERT INTO observations (observation_id, project_id, kind, detail, "
        "recorded_by, recorded_ts) VALUES ('unknown-observation', 'unknown', "
        "'spec_gap', 'unknown project', 'tester', 't')",
        match="observation project is not registered",
    )
    _reject(
        conn,
        "INSERT INTO investigations (investigation_id, project_id, work_id, kind, "
        "trigger_ref, claimed_by, claimed_ts) VALUES ('wrong-investigation', 'sage', "
        "'owned', 'spec_gap', 'obs-1', 'tester', 't')",
        match="investigation ownership must match its work item",
    )
    _reject(
        conn,
        "INSERT INTO escalations (escalation_id, project_id, work_id, exception_type, "
        "detail, raised_by, raised_ts) VALUES ('wrong-escalation', 'sage', 'owned', "
        "'PROGRESS_GAP', 'mismatch', 'tester', 't')",
        match="escalation ownership must match its work item",
    )
    _reject(
        conn,
        "INSERT INTO increment_metrics (increment_id, run_id, arm, project_id, work_id, "
        "recorded_ts) VALUES ('wrong-metric', 'run', 'arm', 'sage', 'owned', 't')",
        match="metric ownership must match its project and work item",
    )


def test_lease_terms_are_immutable_and_leases_are_never_deleted(conn):
    _project(conn)
    _item(conn)
    conn.execute(LEASE, ("l-1", "seek", "gi-1"))
    conn.commit()
    _reject(conn, "UPDATE reasoning_leases SET budget_calls = 99 WHERE lease_id = 'l-1'",
            match="only usage accrual and release")
    _reject(conn, "UPDATE reasoning_leases SET used_calls = -1 WHERE lease_id = 'l-1'",
            match="only usage accrual and release")
    _reject(conn, "UPDATE reasoning_leases SET deadline = '2026-01-02T00:00:00+00:00' "
                  "WHERE lease_id = 'l-1'", match="only usage accrual and release")
    conn.execute("UPDATE reasoning_leases SET used_calls = used_calls + 2, used_ms = used_ms + 500 "
                 "WHERE lease_id = 'l-1'")
    conn.commit()
    _reject(conn, "DELETE FROM reasoning_leases WHERE lease_id = 'l-1'", match="cannot be deleted")
    # Free the slot so the refusals below are the column constraints, not the slot trigger.
    conn.execute("UPDATE reasoning_leases SET released_at = '2026-01-01T00:01:00+00:00', "
                 "outcome = 'completed' WHERE lease_id = 'l-1'")
    conn.commit()
    _reject(conn, "INSERT INTO reasoning_leases (lease_id, project_id, work_id, provider_id, "
                  "budget_calls, budget_ms, granted_at, deadline, outcome) "
                  "VALUES ('l-9', 'seek', 'gi-1', 'p', 1, 1, 't', 't', 'abandoned')", match="CHECK")
    _reject(conn, "INSERT INTO reasoning_leases (lease_id, project_id, work_id, provider_id, "
                  "budget_calls, budget_ms, granted_at, deadline) "
                  "VALUES ('l-8', 'seek', 'ghost-item', 'p', 1, 1, 't', 't')",
            match="lease ownership must match its work item")


def test_investigations_are_append_only_and_use_the_registry_vocabulary(conn):
    _item(conn)
    conn.execute("INSERT INTO investigations (investigation_id, project_id, work_id, kind, "
                 "trigger_ref, claimed_by, claimed_ts) VALUES ('inv-1', 'seek', 'gi-1', "
                 "'missing_artefact', 'obs-1', 'atlas', '2026-01-01T00:00:00+00:00')")
    conn.commit()
    _reject(conn, "INSERT INTO investigations (investigation_id, project_id, work_id, kind, "
                  "trigger_ref, claimed_by, claimed_ts) VALUES ('inv-2', 'seek', 'gi-1', 'vibes', "
                  "'obs-1', 'atlas', 't')", match="CHECK")
    _reject(conn, "INSERT INTO investigations (investigation_id, project_id, work_id, kind, "
                  "trigger_ref, claimed_by, claimed_ts) VALUES ('inv-3', 'seek', 'gi-1', 'spec_gap', "
                  "'  ', 'atlas', 't')", match="CHECK")
    _reject(conn, "UPDATE investigations SET trigger_ref = 'obs-2' WHERE investigation_id = 'inv-1'",
            match="append-only")
    _reject(conn, "DELETE FROM investigations WHERE investigation_id = 'inv-1'",
            match="cannot be deleted")


def test_measurement_rows_are_append_only(conn):
    _project(conn, "seek")
    _item(conn, "gi-1", "seek")
    conn.execute("INSERT INTO increment_metrics (increment_id, run_id, arm, project_id, work_id, "
                 "model_calls, tokens_in, brief_bytes, reattach_bytes, lease_used, accepted, "
                 "rejected, recorded_ts) VALUES ('m-1', 'run-a', 'baseline', 'seek', 'gi-1', 1, 10, "
                 "0, 40, 0, 1, 0, '2026-01-01T00:00:00+00:00')")
    conn.commit()
    _reject(conn, "UPDATE increment_metrics SET brief_bytes = 5 WHERE increment_id = 'm-1'",
            match="append-only")
    _reject(conn, "DELETE FROM increment_metrics WHERE increment_id = 'm-1'", match="cannot be deleted")
    _reject(conn, "INSERT INTO increment_metrics (increment_id, run_id, arm, lease_used, "
                  "recorded_ts) VALUES ('m-2', 'run-a', 'baseline', 2, 't')", match="CHECK")
    _reject(conn, "INSERT INTO increment_metrics (increment_id, run_id, arm, tokens_in, "
                  "recorded_ts) VALUES ('m-3', 'run-a', 'baseline', -1, 't')", match="CHECK")
    _reject(conn, "INSERT INTO increment_metrics (increment_id, run_id, arm, token_measure, "
                  "recorded_ts) VALUES ('m-4', 'run-a', 'baseline', 'guessed', 't')", match="CHECK")


def test_escalations_open_to_closed_only_and_never_deleted(conn):
    _item(conn)
    conn.execute("INSERT INTO escalations (escalation_id, project_id, work_id, exception_type, "
                 "detail, raised_by, raised_ts) VALUES ('esc-1', 'seek', 'gi-1', 'PROGRESS_GAP', "
                 "'over budget', 'pre-investigation-check', '2026-01-01T00:00:00+00:00')")
    conn.commit()
    _reject(conn, "UPDATE escalations SET closed_ts = 't' WHERE escalation_id = 'esc-1'",
            match="only open -> closed")
    _reject(conn, "UPDATE escalations SET detail = 'rewritten' WHERE escalation_id = 'esc-1'",
            match="only open -> closed")
    conn.execute("UPDATE escalations SET status = 'closed', closed_ts = '2026-01-01T01:00:00+00:00' "
                 "WHERE escalation_id = 'esc-1'")
    conn.commit()
    _reject(conn, "DELETE FROM escalations WHERE escalation_id = 'esc-1'", match="cannot be deleted")
    _reject(conn, "INSERT INTO escalations (escalation_id, project_id, work_id, exception_type, "
                  "detail, raised_by, raised_ts) VALUES ('esc-2', 'seek', 'gi-1', 'GOAL_DRIFT', "
                  "'d', 'atlas', 't')", match="CHECK")
    _reject(conn, "INSERT INTO escalations (escalation_id, project_id, work_id, exception_type, "
                  "detail, raised_by, raised_ts) VALUES ('esc-3', 'seek', 'ghost-item', "
                  "'PROGRESS_GAP', 'd', 'atlas', 't')",
            match="escalation ownership must match its work item")


def test_pre_existing_guards_still_hold_after_the_spike_schema(conn):
    _project(conn)
    _item(conn)
    # Direct state writes are still prohibited.
    _reject(conn, "UPDATE work_items SET state = 'Active' WHERE work_id = 'gi-1'",
            match="state change requires audit lineage and passing verification")
    # Work items and evidence are still append-only.
    _reject(conn, "DELETE FROM work_items WHERE work_id = 'gi-1'", match="cannot be deleted")
    conn.execute("INSERT INTO audit_log (work_id, event_type, new_state, actor, timestamp) "
                 "VALUES ('gi-1', 'TRANSITION', 'Assigned', 'atlas', '2026-01-01T00:00:00+00:00')")
    conn.commit()
    audit_id = conn.execute("SELECT audit_id FROM audit_log WHERE work_id = 'gi-1'").fetchone()[0]
    conn.execute("INSERT INTO evidence_refs (work_id, project_id, seq, audit_id, evidence_id) "
                 "VALUES ('gi-1', 'seek', 1, ?, 'ev-1')", (audit_id,))
    conn.commit()
    _reject(conn, "UPDATE evidence_refs SET evidence_id = 'rewritten' WHERE work_id = 'gi-1'",
            match="append-only")
    _reject(conn, "DELETE FROM evidence_refs WHERE work_id = 'gi-1'", match="append-only")
    # Observations are still open -> resolved only, and never deleted.
    conn.execute("INSERT INTO observations (observation_id, project_id, kind, detail, recorded_by, "
                 "recorded_ts) VALUES ('o-1', 'seek', 'spec_gap', 'd', 'atlas', 't')")
    conn.commit()
    _reject(conn, "UPDATE observations SET detail = 'rewritten' WHERE observation_id = 'o-1'",
            match="only open -> resolved")
    _reject(conn, "UPDATE observations SET resolved_by = 'atlas', resolved_ts = 't' "
                  "WHERE observation_id = 'o-1'", match="only open -> resolved")
    _reject(conn, "DELETE FROM observations WHERE observation_id = 'o-1'", match="cannot be deleted")
    conn.execute("UPDATE observations SET status = 'resolved', resolved_by = 'manager', "
                 "resolved_ts = 't2' WHERE observation_id = 'o-1'")
    conn.commit()
    assert conn.execute("SELECT status FROM observations WHERE observation_id = 'o-1'").fetchone()[0] == "resolved"
