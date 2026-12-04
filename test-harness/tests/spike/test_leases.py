"""Reasoning Leases (ADR-006 §1.3): one coding slot, deterministic grant order."""
from __future__ import annotations

import sqlite3
from datetime import timedelta
from types import SimpleNamespace

import pytest

from exceptions import Thresholds
from services.leases import (
    DEFAULT_LEASE_CALLS,
    DEFAULT_LEASE_MS,
    LeaseConflict,
    LeaseNotFound,
    ReasoningLeases,
)
from services.programme import ProgrammeState, utc
from services.projects import ProjectRegistry
from services.register import Register
from services.state_machine import Actor, StateMachine
from status.derive import Status

# Time-based detections are switched off so project colour comes only from structure.
LOOSE = Thresholds(
    progress_gap=timedelta(days=400),
    progress_gap_human=timedelta(days=400),
    verification_delay=timedelta(days=400),
    long_term_block=timedelta(days=400),
    long_term_block_human=timedelta(days=400),
)


def _item(register, work_id, project_id, reasoning_class, *, assigned="atlas", cost=1000):
    return register.create(
        work_id, project_id, f"{work_id} done criterion", "slot-loader",
        assigned_to=assigned, item_type="Execution", work_type="code",
        reasoning_class=reasoning_class, estimated_cost_ms=cost,
    )


@pytest.fixture
def slot(conn):
    """Three projects whose derived colour is RED, AMBER and GREEN by construction."""
    register = Register(conn)
    projects = ProjectRegistry(conn)
    state_machine = StateMachine(conn)
    programme = ProgrammeState(conn, LOOSE)
    leases = ReasoningLeases(conn, projects, programme)

    for project_id in ("red-proj", "amber-proj", "green-proj"):
        projects.register(project_id, "architecture/ADR-006", f"panel-parade/{project_id}")

    _item(register, "red-large", "red-proj", "large")
    _item(register, "red-unowned", "red-proj", "small", assigned=None)  # OWNERSHIP_GAP -> RED
    _item(register, "amber-large", "amber-proj", "large")
    _item(register, "amber-blocked", "amber-proj", "small")
    state_machine.transition("amber-blocked", "Active", Actor("atlas", "worker"), "activity")
    state_machine.transition("amber-blocked", "Blocked", Actor("atlas", "worker"),
                             "waiting on the intent owner")
    _item(register, "green-large-a", "green-proj", "large")
    _item(register, "green-large-b", "green-proj", "large")
    _item(register, "green-deterministic", "green-proj", "deterministic")

    return SimpleNamespace(conn=conn, register=register, projects=projects,
                           state_machine=state_machine, programme=programme, leases=leases)


def test_project_colour_is_derived_not_stored(slot, ts):
    colour = {p: slot.programme.project_status(p, ts).status
              for p in ("red-proj", "amber-proj", "green-proj")}
    assert colour == {"red-proj": Status.RED, "amber-proj": Status.AMBER,
                      "green-proj": Status.GREEN}
    assert slot.projects.get("red-proj").status == "active"


def test_candidate_order_is_red_then_amber_then_green_oldest_first(slot, ts):
    order = [row["work_id"] for row in slot.leases.candidates(ts)]
    assert order == ["red-large", "amber-large", "green-large-a", "green-large-b"]

    granted = []
    for _ in range(4):
        lease = slot.leases.grant(provider_id="atlas", as_of=ts)
        granted.append((lease.project_id, lease.work_id))
        assert slot.leases.active().lease_id == lease.lease_id
        slot.leases.release(lease.lease_id, "completed", as_of=ts)
    assert granted == [("red-proj", "red-large"), ("amber-proj", "amber-large"),
                       ("green-proj", "green-large-a"), ("green-proj", "green-large-b")]

    # A lease is a one-shot allowance: a released item is not re-offered by the slot.
    assert slot.leases.candidates(ts) == ()
    with pytest.raises(LookupError, match="no slot-eligible work"):
        slot.leases.grant(provider_id="atlas", as_of=ts)
    assert [lease.outcome for lease in slot.leases.history()] == ["completed"] * 4


def test_only_large_reasoning_class_is_slot_eligible(slot, ts):
    eligible = {row["work_id"] for row in slot.leases.candidates(ts)}
    assert eligible == {"red-large", "amber-large", "green-large-a", "green-large-b"}
    assert slot.leases.grant(provider_id="atlas", as_of=ts).work_id == "red-large"


def test_blocked_and_terminal_items_are_not_eligible(slot, ts):
    assert "amber-blocked" not in {r["work_id"] for r in slot.leases.candidates(ts)}

    slot.state_machine.transition("green-large-b", "Active", Actor("atlas", "worker"), "activity")
    slot.state_machine.transition("green-large-b", "Claimed Complete", Actor("atlas", "worker"),
                                  "implementation/services/leases.py#L1-L10")
    assert "green-large-b" not in {r["work_id"] for r in slot.leases.candidates(ts)}


def test_one_active_lease_at_a_time_in_code_and_in_the_database(slot, ts):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts)

    with pytest.raises(LeaseConflict):
        slot.leases.grant(provider_id="other-provider", as_of=ts)

    with pytest.raises(sqlite3.IntegrityError, match="one active reasoning lease"):
        slot.conn.execute(
            """INSERT INTO reasoning_leases
               (lease_id, project_id, work_id, provider_id, budget_calls, budget_ms,
                granted_at, deadline, released_at, outcome)
               VALUES ('raw-lease', ?, ?, 'other', 1, 1, ?, ?, NULL, NULL)""",
            (lease.project_id, lease.work_id, lease.granted_at, lease.deadline))
        slot.conn.commit()
    slot.conn.rollback()

    slot.leases.release(lease.lease_id, "completed", as_of=ts)
    assert lease.lease_id in [row["lease_id"] for row in slot.conn.execute(
        "SELECT lease_id FROM reasoning_leases WHERE released_at IS NOT NULL")]

    # A released lease cannot be reopened, so the slot cannot be double-granted by
    # rewriting history.
    with pytest.raises(sqlite3.IntegrityError, match="only usage accrual and release"):
        slot.conn.execute("UPDATE reasoning_leases SET released_at = NULL, outcome = NULL "
                          "WHERE lease_id = ?", (lease.lease_id,))
        slot.conn.commit()
    slot.conn.rollback()

    second = slot.leases.grant(provider_id="other-provider", as_of=ts)
    assert second.lease_id != lease.lease_id
    assert second.work_id != lease.work_id
    assert slot.conn.execute(
        "SELECT COUNT(*) FROM reasoning_leases WHERE released_at IS NULL").fetchone()[0] == 1


def test_lease_terms_are_immutable_and_usage_only_accrues(slot, ts):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts)

    accrued = slot.leases.accrue(lease.lease_id, calls=2, ms=400)
    assert (accrued.used_calls, accrued.used_ms) == (2, 400)

    with pytest.raises(sqlite3.IntegrityError, match="only usage accrual and release"):
        slot.conn.execute("UPDATE reasoning_leases SET budget_calls = 99 WHERE lease_id = ?",
                          (lease.lease_id,))
        slot.conn.commit()
    slot.conn.rollback()
    with pytest.raises(sqlite3.IntegrityError, match="only usage accrual and release"):
        slot.conn.execute("UPDATE reasoning_leases SET used_calls = 0 WHERE lease_id = ?",
                          (lease.lease_id,))
        slot.conn.commit()
    slot.conn.rollback()
    with pytest.raises(sqlite3.IntegrityError, match="cannot be deleted"):
        slot.conn.execute("DELETE FROM reasoning_leases WHERE lease_id = ?", (lease.lease_id,))
        slot.conn.commit()
    slot.conn.rollback()


def test_budget_defaults_come_from_the_declared_estimate(slot, ts):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts)

    assert lease.budget_calls == DEFAULT_LEASE_CALLS
    assert lease.budget_ms == slot.register.get(lease.work_id).estimated_cost_ms == 1000
    assert utc(lease.deadline) - utc(lease.granted_at) == timedelta(milliseconds=1000)


def test_over_budget_parks_the_project_and_raises_a_progress_gap(slot, ts):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts, budget_calls=2, budget_ms=5000)
    over = slot.leases.accrue(lease.lease_id, calls=3, ms=100)

    assert over.outcome == "over_budget"
    assert over.released_at is not None
    assert over.lease_id == lease.lease_id
    assert slot.projects.get("red-proj").status == "parked"
    assert slot.leases.active() is None
    escalation = next(e for e in slot.programme.escalations() if "over_budget" in e.detail)
    assert escalation.type.value == "PROGRESS_GAP"
    assert escalation.project_id == "red-proj"
    assert any("over_budget" in (r.detail or "") for r in slot.programme.ledger(ts))
    assert (slot.projects.get("red-proj").reasoning_budget_calls,
            slot.projects.get("red-proj").reasoning_budget_ms) == (3, 100)

    parked_work = {r["work_id"] for r in slot.leases.candidates(ts)}
    assert "red-large" not in parked_work
    assert slot.leases.grant(provider_id="atlas", as_of=ts).work_id == "amber-large"


def test_expired_leases_are_released_at_the_deadline(slot, ts):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts, budget_ms=1000)

    assert slot.leases.expire_stale(as_of=ts) == ()
    assert slot.leases.active() is not None

    expired = slot.leases.expire_stale(as_of=ts + timedelta(milliseconds=1001))
    assert [lease.outcome for lease in expired] == ["expired"]
    assert slot.leases.active() is None
    assert slot.projects.get(lease.project_id).reasoning_budget_ms == 0
    assert slot.leases.history(lease.project_id)[0].outcome == "expired"


def test_released_budget_is_charged_to_the_project(slot, ts):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts, budget_calls=4, budget_ms=4000)
    slot.leases.accrue(lease.lease_id, calls=3, ms=1500)
    released = slot.leases.release(lease.lease_id, "completed", as_of=ts)

    project = slot.projects.get(lease.project_id)
    assert (project.reasoning_budget_calls, project.reasoning_budget_ms) == (3, 1500)
    assert released.outcome == "completed"

    with pytest.raises(ValueError, match="already released"):
        slot.leases.release(lease.lease_id, "parked", as_of=ts)
    with pytest.raises(ValueError, match="unknown lease outcome"):
        slot.leases.release(lease.lease_id, "abandoned", as_of=ts)
    with pytest.raises(LeaseNotFound):
        slot.leases.accrue("lease-missing-1", calls=1)
    with pytest.raises(ValueError, match="provider_id is required"):
        slot.leases.grant(provider_id=" ", as_of=ts)


@pytest.mark.parametrize("outcome", ["blocked", "failed"])
def test_failure_outcomes_release_usage_and_exclude_candidate(slot, ts, outcome):
    lease = slot.leases.grant(provider_id="atlas", as_of=ts)
    slot.leases.accrue(lease.lease_id, calls=1, ms=250)

    released = slot.leases.release(lease.lease_id, outcome, as_of=ts)

    assert released.outcome == outcome
    assert released.released_at is not None
    assert (released.used_calls, released.used_ms) == (1, 250)
    assert slot.leases.active() is None
    assert lease.work_id not in {row["work_id"] for row in slot.leases.candidates(ts)}
    with pytest.raises(ValueError, match="already released"):
        slot.leases.release(lease.lease_id, outcome, as_of=ts)
    assert (slot.projects.get(lease.project_id).reasoning_budget_calls,
            slot.projects.get(lease.project_id).reasoning_budget_ms) == (1, 250)


def test_grant_without_eligible_work_refuses_the_slot(conn, ts):
    projects = ProjectRegistry(conn)
    projects.register("solo", "architecture/ADR-006", "panel-parade/solo")
    _item(Register(conn), "solo-small", "solo", "small")
    leases = ReasoningLeases(conn, projects, ProgrammeState(conn, LOOSE))

    assert leases.candidates(ts) == ()
    with pytest.raises(LookupError, match="no slot-eligible work"):
        leases.grant(provider_id="atlas", as_of=ts)
