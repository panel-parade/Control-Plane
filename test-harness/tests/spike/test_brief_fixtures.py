"""The three checked-in brief fixtures (ADR-006 §1.4, deliverable 5).

Each fixture is recompiled from the seeded workload and compared against the
checked-in JSON: the normalised canonical bytes and the bundle id must match
exactly. Fixture regeneration is therefore a test, not a manual step.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from brief_normalise import normalise
from briefs.compiler import BRIEF_CHAR_CAP, BRIEF_SCHEMA
from spike.load_seed import REPO_ROOT, line_digest

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures" / "briefs"
AS_OF = "2026-01-06T10:00:00+00:00"

CONTRACT_FIELDS = {
    "schema", "project_id", "work_id", "generated_at", "intent", "derived_status",
    "done_criterion", "open_exceptions", "relevant_observations", "evidence_gap",
    "pending_decisions", "evidence_bundle", "verification", "budget", "next_action",
}

#: (fixture name, project_id, work_id) - one contained, one repository-dependent,
#: one that a Pre-Investigation Check refuses.
FIXTURES = [
    ("seek-contained", "seek", "seek-cross-project-observations"),
    ("sage-repository-dependent", "sage", "sage-lease-grant-order"),
    ("seek-gate-refused", "seek", "seek-observation-duplicate-check"),
]


def _fixture(name: str) -> dict:
    return json.loads((FIXTURE_DIR / f"{name}.json").read_text(encoding="utf-8"))


def _refusal_item() -> tuple[str, str]:
    return ("seek", "seek-observation-duplicate-check")


def _replay_refusal(world):
    project_id, work_id = _refusal_item()
    return world.gate.claim(
        project_id,
        work_id,
        "duplicate_detected",
        trigger_ref=world.observation_id(project_id, "duplicate_detected", work_id),
        claimed_by=project_id,
        as_of=AS_OF,
    )


def test_all_three_fixtures_are_checked_in():
    names = {path.stem for path in FIXTURE_DIR.glob("*.json")}
    assert names == {name for name, _, _ in FIXTURES}
    projects = {fixture["project_id"] for _, fixture in
                ((name, _fixture(name)) for name, _, _ in FIXTURES)}
    assert projects == {"seek", "sage"}, "fixtures must span both projects"


@pytest.mark.parametrize("name,project_id,work_id", FIXTURES)
def test_fixture_matches_the_compiled_brief(world, name, project_id, work_id):
    fixture = _fixture(name)
    if name == "seek-gate-refused":
        assert _replay_refusal(world).granted is False

    brief = world.compiler.compile(project_id, work_id, as_of=AS_OF)
    compiled = normalise(brief.payload)

    assert compiled["canonical"] == normalise(fixture["brief"])["canonical"]
    assert compiled["bundle_id"] == fixture["normalised_bundle_id"]
    assert brief.payload["schema"] == BRIEF_SCHEMA
    assert set(brief.payload) == CONTRACT_FIELDS
    assert brief.char_count <= BRIEF_CHAR_CAP


def test_contained_fixture_needs_nothing_outside_the_register(world):
    fixture = _fixture("seek-contained")
    assert fixture["brief"]["evidence_gap"] is True
    assert fixture["brief"]["evidence_bundle"] == []
    assert fixture["brief"]["verification"]["command"].startswith("python -m pytest")
    assert fixture["brief"]["budget"]["max_wall_clock_ms"] == 45000
    assert fixture["brief"]["derived_status"] == "GREEN"


def test_repository_dependent_fixture_carries_asserted_evidence_only(world):
    brief = _fixture("sage-repository-dependent")["brief"]
    assert brief["evidence_gap"] is False
    assert len(brief["evidence_bundle"]) == 2
    for entry in brief["evidence_bundle"]:
        digest = line_digest(REPO_ROOT, entry["path"], entry["line_start"], entry["line_end"])
        assert digest in entry["why"], "evidence must assert real checked-in lines"
        assert entry["why"].startswith("TRANSITION attached")
    assert brief["derived_status"] == "RED"
    assert {e["kind"] for e in brief["open_exceptions"]} == {"VERIFICATION_FAILURE", "OWNERSHIP_GAP"}
    assert brief["pending_decisions"] == ["sage-slot-decision"]


def test_repository_dependent_fixture_shows_the_cross_project_finding(world):
    brief = _fixture("sage-repository-dependent")["brief"]
    finding = brief["relevant_observations"][0]
    assert finding["kind"] == "stale_reference"
    assert finding["status"] == "open"
    assert "SEEK reviewed" in finding["summary"]

    # Observation ids are volatile between runs; the finding itself is not.
    live = world.observations.cross_project("sage")
    assert [o.kind for o in live] == ["stale_reference"]
    assert live[0].project_id == "seek"
    assert live[0].detail == finding["summary"]


def test_gate_refusal_fixture_records_the_refusal_as_an_observation(world):
    fixture = _fixture("seek-gate-refused")
    refusal = _replay_refusal(world)

    assert refusal.code == fixture["gate_refusal"]["code"] == "duplicate_open_observation"
    assert refusal.blocking_observation_id == world.observation_id(
        "seek", "duplicate_detected", "seek-observation-duplicate-check")
    assert refusal.blocking_observation_id in refusal.reason
    recorded = world.observations.get(refusal.refusal_observation_id)
    assert recorded.detail == f"REFUSED {refusal.code}: {refusal.reason}"
    assert recorded.work_id == "seek-observation-duplicate-check"

    summaries = [o["summary"] for o in fixture["brief"]["relevant_observations"]]
    assert any(s.startswith("REFUSED duplicate_open_observation:") for s in summaries)
    assert len(world.gate.investigations("seek", "seek-observation-duplicate-check")) == 0


def test_no_brief_field_carries_transcript_or_narrative(world):
    for name, project_id, work_id in FIXTURES:
        brief = world.compiler.compile(project_id, work_id, as_of=AS_OF)
        assert brief.payload["intent"] == f"{project_id}/{work_id}: {brief.payload['done_criterion']}"
        assert all(isinstance(o, dict) and set(o) == {"kind", "age_min"}
                   for o in brief.payload["open_exceptions"])
        assert all(set(o) == {"observation_id", "kind", "summary", "status"}
                   for o in brief.payload["relevant_observations"])
