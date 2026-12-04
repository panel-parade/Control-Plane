"""Pre-Investigation Check (ADR-006 §1.5): refusals are the primary success signal."""
from __future__ import annotations

import pytest

from services.investigation import (
    DEFAULT_INVESTIGATION_LIMIT,
    GRANTED,
    REFUSAL_CODES,
    InvestigationGate,
    limit_for,
)

SEEK_ITEM = "seek-observation-duplicate-check"
SAGE_ITEM = "sage-reinvestigation-limit"


def _refused(decision) -> None:
    assert decision.granted is False
    assert decision.code in REFUSAL_CODES
    assert decision.reason
    assert decision.investigation_id is None
    assert decision.refusal_observation_id is not None


def _refusal_observation(world, decision):
    recorded = world.observations.get(decision.refusal_observation_id)
    assert recorded is not None
    assert recorded.detail == f"REFUSED {decision.code}: {decision.reason}"
    assert recorded.project_id == decision.project_id
    assert recorded.work_id == decision.work_id
    assert recorded.status == "open"
    return recorded


def test_rule_one_duplicate_open_observation(world):
    trigger = world.observation_id("seek", "duplicate_detected", SEEK_ITEM)
    decision = world.gate.claim("seek", SEEK_ITEM, "duplicate_detected",
                                trigger_ref=trigger, claimed_by="atlas")

    _refused(decision)
    assert decision.code == "duplicate_open_observation"
    assert decision.blocking_observation_id == trigger
    assert trigger in decision.reason
    assert _refusal_observation(world, decision).kind == "duplicate_detected"
    assert world.gate.investigations("seek", SEEK_ITEM) == ()


def test_rule_two_no_new_evidence_since_last_observation(world):
    first = world.gate.claim(
        "seek", SEEK_ITEM, "duplicate_detected",
        trigger_ref=world.observation_id("seek", "duplicate_detected", SEEK_ITEM),
        claimed_by="atlas")
    assert first.granted is False

    second = world.gate.claim("seek", SEEK_ITEM, "verification_issue",
                              trigger_ref=first.refusal_observation_id, claimed_by="atlas")

    _refused(second)
    assert second.code == "no_new_evidence"
    assert "no evidence attached since" in second.reason
    assert _refusal_observation(world, second).kind == "verification_issue"
    assert world.gate.investigations("seek", SEEK_ITEM) == ()


def test_rule_three_trigger_must_be_an_open_observation_or_open_exception(world):
    decision = world.gate.claim("sage", "sage-lease-grant-order", "spec_gap",
                                trigger_ref="some-prose-that-is-not-a-trigger",
                                claimed_by="atlas")

    _refused(decision)
    assert decision.code == "trigger_invalid"
    assert _refusal_observation(world, decision).detail.startswith("REFUSED trigger_invalid:")

    foreign = world.gate.claim(
        "seek", "seek-cross-project-observations", "spec_gap",
        trigger_ref=world.observation_id("seek", "duplicate_detected", SEEK_ITEM),
        claimed_by="atlas")
    assert foreign.granted is False and foreign.code == "trigger_invalid"


def test_open_derived_exception_is_a_valid_trigger(world, ts):
    ledger = world.programme.ledger(ts)
    trigger = next(e.exception_id for e in ledger
                   if e.work_id == "sage-slot-decision" and e.status.value == "open")

    decision = world.gate.claim("sage", "sage-slot-decision", "spec_gap",
                                trigger_ref=trigger, claimed_by="atlas", as_of=ts)

    assert decision.granted is True and decision.code == GRANTED
    assert decision.investigation_id == "inv-sage-slot-decision-1"
    assert decision.refusal_observation_id is None


def test_rule_four_reinvestigation_limit_escalates_to_the_intent_owner(world):
    trigger = world.observation_id("sage", "missing_artefact", SAGE_ITEM)
    granted = [
        world.gate.claim("sage", SAGE_ITEM, kind, trigger_ref=trigger, claimed_by="atlas")
        for kind in ("verification_issue", "spec_gap")
    ]
    assert [d.granted for d in granted] == [True, True]
    assert [d.investigation_id for d in granted] == [f"inv-{SAGE_ITEM}-1", f"inv-{SAGE_ITEM}-2"]
    assert len(world.gate.investigations("sage", SAGE_ITEM)) == 2

    third = world.gate.claim("sage", SAGE_ITEM, "reproduction_issue",
                             trigger_ref=trigger, claimed_by="atlas")

    _refused(third)
    assert third.code == "reinvestigation_limit"
    assert f"limit {DEFAULT_INVESTIGATION_LIMIT}" in third.reason
    assert _refusal_observation(world, third).kind == "reproduction_issue"
    assert len(world.gate.investigations("sage", SAGE_ITEM)) == 2

    escalation = next(e for e in world.programme.escalations()
                      if e.work_id == SAGE_ITEM and "reinvestigation_limit" in e.detail)
    assert escalation.type.value == "PROGRESS_GAP"
    assert any("reinvestigation_limit" in (r.detail or "") for r in world.programme.ledger())


def test_investigation_limit_is_per_project(world):
    strict = InvestigationGate(world.conn, world.observations, world.programme,
                               default_limit=DEFAULT_INVESTIGATION_LIMIT, limits={"sage": 1})
    trigger = world.observation_id("sage", "missing_artefact", SAGE_ITEM)

    first = strict.claim("sage", SAGE_ITEM, "verification_issue", trigger_ref=trigger,
                         claimed_by="atlas")
    second = strict.claim("sage", SAGE_ITEM, "spec_gap", trigger_ref=trigger, claimed_by="atlas")

    assert first.granted is True
    assert second.granted is False and second.code == "reinvestigation_limit"
    assert limit_for("sage", 2, {"sage": 1}) == 1
    assert limit_for("seek", 2, {"sage": 1}) == 2
    with pytest.raises(ValueError):
        limit_for("sage", 2, {"sage": 0})


def test_governance_kinds_are_reserved_to_the_intent_owner(world):
    with pytest.raises(ValueError, match="operational kinds only"):
        world.gate.claim("sage", SAGE_ITEM, "strategic_direction",
                         trigger_ref=world.observation_id("sage", "missing_artefact", SAGE_ITEM),
                         claimed_by="atlas")
    with pytest.raises(ValueError, match="trigger_ref is required"):
        world.gate.claim("sage", SAGE_ITEM, "spec_gap", trigger_ref=" ", claimed_by="atlas")
    with pytest.raises(ValueError, match="claimed_by is required"):
        world.gate.claim("sage", SAGE_ITEM, "spec_gap",
                         trigger_ref=world.observation_id("sage", "missing_artefact", SAGE_ITEM),
                         claimed_by=" ")


def test_gate_only_sees_items_of_the_claiming_project(world):
    trigger = world.observation_id("sage", "missing_artefact", SAGE_ITEM)
    with pytest.raises(LookupError, match="work item not found"):
        world.gate.claim("seek", "no-such-item", "spec_gap", trigger_ref=trigger,
                         claimed_by="atlas")
    with pytest.raises(LookupError, match="not a work item of project"):
        world.gate.claim("seek", SAGE_ITEM, "spec_gap", trigger_ref=trigger, claimed_by="atlas")


def test_every_refusal_is_recorded_as_an_observation(world):
    decisions = [
        world.gate.claim("seek", SEEK_ITEM, "duplicate_detected",
                         trigger_ref=world.observation_id("seek", "duplicate_detected", SEEK_ITEM),
                         claimed_by="atlas"),
        world.gate.claim("seek", SEEK_ITEM, "verification_issue", trigger_ref="not-a-trigger",
                         claimed_by="atlas"),
        world.gate.claim("sage", "sage-lease-grant-order", "spec_gap",
                         trigger_ref="not-a-trigger", claimed_by="atlas"),
    ]
    assert [d.granted for d in decisions] == [False, False, False]
    assert [d.code for d in decisions] == [
        "duplicate_open_observation", "no_new_evidence", "trigger_invalid"]
    refusals = [o for o in world.observations.for_work_item(SEEK_ITEM)
                if o.detail.startswith("REFUSED ")]
    assert len(refusals) == 2
    assert {o.refusal_observation_id for o in decisions[:2]} <= {r.observation_id for r in refusals}
