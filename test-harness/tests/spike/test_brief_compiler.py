"""Project Brief compiler: byte reproducibility, the hard cap, and register-only sourcing."""

import hashlib

import pytest

from briefs.compiler import (
    BRIEF_CHAR_CAP,
    BRIEF_SCHEMA,
    BriefCompiler,
    BriefError,
    OverScoped,
    VerificationCommandMissing,
)
from services.register import Register
from services.state_machine import Actor

BRIEF_FIELDS = {
    "schema", "project_id", "work_id", "generated_at", "intent", "derived_status",
    "done_criterion", "open_exceptions", "relevant_observations", "evidence_gap",
    "pending_decisions", "evidence_bundle", "verification", "budget", "next_action",
}


def test_a_brief_is_byte_reproducible(world):
    first = world.compiler.compile("seek", "seek-cross-project-observations")
    second = world.compiler.compile("seek", "seek-cross-project-observations")

    assert first.canonical == second.canonical
    assert first.byte_count == second.byte_count
    assert first.bundle_id == second.bundle_id
    assert first.bundle_id == hashlib.sha256(first.canonical.encode("utf-8")).hexdigest()


def test_canonical_form_is_key_sorted_compact_json(world):
    import json

    brief = world.compiler.compile("sage", "sage-lease-grant-order")
    assert brief.canonical == json.dumps(
        json.loads(brief.canonical), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    assert set(brief.payload) == BRIEF_FIELDS
    assert brief.payload["schema"] == BRIEF_SCHEMA
    assert brief.char_count <= BRIEF_CHAR_CAP


def test_a_second_project_compiles_the_same_item_to_the_same_bytes(world):
    again = world.compiler.compile("sage", "sage-lease-grant-order")
    fresh = world.compiler.compile("sage", "sage-lease-grant-order")
    assert (again.bundle_id, again.char_count) == (fresh.bundle_id, fresh.char_count)


def test_cross_project_observation_is_carried_into_the_brief(world):
    brief = world.compiler.compile("sage", "sage-lease-grant-order")
    foreign = [o for o in brief.payload["relevant_observations"]
               if o["kind"] == "stale_reference"]
    assert len(foreign) == 1
    assert "sage-lease-grant-order" in foreign[0]["summary"]


def test_pending_decisions_come_from_the_register(world):
    assert world.compiler.compile("sage", "sage-lease-grant-order").payload["pending_decisions"] == [
        "sage-slot-decision"]
    assert world.compiler.compile("seek", "seek-cross-project-observations").payload[
        "pending_decisions"] == []


def test_evidence_bundle_asserts_registered_locators_only(world):
    brief = world.compiler.compile("sage", "sage-lease-grant-order")
    bundle = brief.payload["evidence_bundle"]
    assert [entry["path"] for entry in bundle] == [
        "implementation/status/derive.py", "implementation/status/derive.py",
        "implementation/exceptions/detect.py"]
    assert [entry["line_start"] for entry in bundle] == [39, 39, 45]
    assert [entry["line_end"] for entry in bundle] == [44, 44, 60]
    assert all(entry["why"].startswith("TRANSITION attached ") for entry in bundle)
    assert brief.payload["evidence_gap"] is False


def test_t1_evidence_is_compiled_for_a_lease_eligible_item(world):
    project_id = "made-runtime"
    work_id = "made-runtime-t1-evidence"
    locator = (
        "runtime/coding_provider_v1.py#L100-L109"
        "@sha256:6a1958027cee02877425a0d3c3c4e689d38c22c5c493aa0c99dd843e9cb452d1"
    )
    world.projects.register(project_id, "experiment-artifacts/PROVISIONING.md", "panel-parade/MADE-runtime")
    world.register.create(
        work_id,
        project_id,
        "Document the provider workspace evidence path | verify: python -c \"assert True\" "
        "| expect: exit code 0",
        "test",
        assigned_to="atlas",
        item_type="Execution",
        work_type="document",
        reasoning_class="large",
        estimated_cost_ms=600000,
    )

    activated = world.state_machine.transition(
        work_id, "Active", Actor("atlas", "worker"), locator)

    assert activated.accepted
    assert world.register.get(work_id).evidence_refs == (locator,)
    assert work_id in {row["work_id"] for row in world.leases.candidates()}
    brief = world.compiler.compile(project_id, work_id)
    assert brief.payload["evidence_bundle"] == [{
        "path": "runtime/coding_provider_v1.py",
        "line_start": 100,
        "line_end": 109,
        "why": f"TRANSITION attached {locator} at seq 1",
    }]
    assert brief.payload["evidence_gap"] is False


def test_missing_ranges_are_left_null_never_invented(conn, world):
    register = Register(conn)
    register.create(
        "seek-document-without-lines", "seek",
        "A guidance note records the parking rule", "spike-loader",
        assigned_to="atlas", item_type="Execution", work_type="document",
        reasoning_class="deterministic",
    )
    world.state_machine.transition(
        "seek-document-without-lines", "Active", Actor("atlas", "worker"),
        "activity:documentation")
    world.state_machine.transition(
        "seek-document-without-lines", "Claimed Complete", Actor("atlas", "worker"),
        "specifications/Observation-Registry-Spec.md")

    brief = world.compiler.compile("seek", "seek-document-without-lines")
    assert brief.payload["evidence_bundle"] == [{
        "path": "activity:documentation",
        "line_start": None, "line_end": None,
        "why": "TRANSITION attached activity:documentation at seq 1",
    }, {
        "path": "specifications/Observation-Registry-Spec.md",
        "line_start": None, "line_end": None,
        "why": "TRANSITION attached specifications/Observation-Registry-Spec.md at seq 2",
    }]
    assert brief.payload["verification"] == {"command": None, "expected": None}


def test_verification_clause_is_read_from_the_done_criterion(world):
    verification = world.compiler.compile("seek", "seek-cross-project-observations").payload[
        "verification"]
    assert verification == {
        "command": "python -m pytest -q tests/spike/test_cross_project.py",
        "expected": "exit-0",
    }


def test_code_and_investigation_work_require_a_command(conn, world):
    Register(conn).create(
        "sage-code-without-command", "sage", "Implement the lease trigger", "spike-loader",
        assigned_to="atlas", item_type="Execution", work_type="code", reasoning_class="large",
    )
    with pytest.raises(VerificationCommandMissing) as excinfo:
        world.compiler.compile("sage", "sage-code-without-command")
    assert excinfo.value.code == "VERIFICATION_COMMAND_MISSING"


def test_an_over_scoped_item_is_split_never_truncated(conn, world):
    Register(conn).create(
        "seek-over-scoped", "seek",
        "Everything about the programme " + "and every detail of it " * 600
        + "| verify: python -m pytest -q | expect: exit-0",
        "spike-loader", assigned_to="atlas", item_type="Validation",
        work_type="verification", reasoning_class="small",
    )
    with pytest.raises(OverScoped) as excinfo:
        world.compiler.compile("seek", "seek-over-scoped")
    assert excinfo.value.code == "OVER_SCOPED"
    assert str(BRIEF_CHAR_CAP) in str(excinfo.value)


def test_briefs_are_compileable_only_for_items_of_their_project(world):
    with pytest.raises(BriefError):
        world.compiler.compile("seek", "sage-lease-grant-order")
    with pytest.raises(BriefError):
        world.compiler.compile("seek", "no-such-work-id")


def test_budget_comes_from_the_active_lease_when_one_is_granted(world):
    before = world.compiler.compile("seek", "seek-observation-duplicate-check").payload["budget"]
    assert before == {"max_model_calls": 6, "max_wall_clock_ms": 90000}

    lease = world.leases.grant(provider_id="codex", budget_calls=3, budget_ms=45000)
    during = world.compiler.compile("seek", lease.work_id).payload["budget"]
    assert during == {"max_model_calls": 3, "max_wall_clock_ms": 45000}
