"""Minimum viable verification adapter (ADR-006 §4)."""
from __future__ import annotations

import sys

import pytest

from briefs.compiler import BriefCompiler
from services.programme import ProgrammeState
from verification.adapter import (
    LocalExecutionSource,
    evidence_records,
    run_command,
    sha256_bytes,
    sha256_file,
    verify_execution,
)
from verification.checks import VerificationStatus
from verification.evidence import EvidenceType
from verification.transition import can_claim_complete
from verification.validation import InvalidEvidenceError
from services.state_machine import Actor

PASS_SCRIPT = (
    "import sys\n"
    "sys.stdout.buffer.write(b'done')\n"
    "sys.stderr.buffer.write(b'note')\n"
    "open('result.txt', 'wb').write(b'artifact bytes')\n"
)
FAIL_SCRIPT = "import sys\nsys.stderr.buffer.write(b'boom')\nsys.exit(3)\n"


def _run(tmp_path, script_name, body, execution_id="exec-1", artefacts=()):
    (tmp_path / script_name).write_text(body, encoding="utf-8")
    return run_command(
        execution_id, f'"{sys.executable}" {script_name}',
        cwd=tmp_path, artefacts=artefacts,
    )


def test_the_declared_command_is_executed_and_hashed(tmp_path):
    result = _run(tmp_path, "emit.py", PASS_SCRIPT, artefacts=("result.txt",))

    assert result.exit_code == 0
    assert result.outcome == "exit-0"
    assert result.command == f'"{sys.executable}" emit.py'
    assert result.stdout_sha256 == sha256_bytes(b"done")
    assert result.stderr_sha256 == sha256_bytes(b"note")
    # What the adapter carries forward is the hashed digests, not the raw streams.
    assert result.output_bytes == 128 + len("result.txt") + 64
    assert result.duration_ms >= 0
    assert [(a.path, a.sha256) for a in result.artefacts] == [
        ("result.txt", sha256_file(tmp_path / "result.txt"))]
    assert result.artefacts[0].sha256 == sha256_bytes(b"artifact bytes")


def test_a_second_run_of_the_same_command_rehashes_identical_bytes(tmp_path):
    first = _run(tmp_path, "emit.py", PASS_SCRIPT, artefacts=("result.txt",))
    second = _run(tmp_path, "emit.py", PASS_SCRIPT, artefacts=("result.txt",))

    assert first.stdout_sha256 == second.stdout_sha256
    assert first.artefacts == second.artefacts
    assert first.execution_id == second.execution_id


def test_the_exit_code_is_checked_against_the_declared_expectation(tmp_path, ts):
    result = _run(tmp_path, "boom.py", FAIL_SCRIPT)

    assert result.exit_code == 3
    assert result.outcome == "exit-3"

    mismatch = verify_execution("seek-work", result, "exit-0", ts)
    assert mismatch.status is VerificationStatus.FAIL
    assert [f.reason for f in mismatch.detail] == ["OUTCOME_MISMATCH: got 'exit-3'"]
    assert verify_execution("seek-work", result, "exit-3", ts).status is VerificationStatus.PASS


def test_records_are_typed_and_bound_to_the_measured_digests(tmp_path, ts):
    result = _run(tmp_path, "emit.py", PASS_SCRIPT, artefacts=("result.txt",))
    records = evidence_records("seek-work", result, "atlas", ts)

    assert [r.type for r in records] == [EvidenceType.TOOL_EXECUTION, EvidenceType.ARTIFACT]
    assert {r.work_id for r in records} == {"seek-work"}
    assert records[0].evidence_id == records[0].reference == "exec-1"
    assert records[1].reference == f"result.txt@sha256:{result.artefacts[0].sha256}"
    assert records[1].evidence_id == f"artefact-{result.artefacts[0].sha256[:16]}"
    assert all(r.attached_by == "atlas" and r.attached_ts == ts for r in records)
    assert can_claim_complete("seek-work", records)
    assert not can_claim_complete("other-work", records)


def test_a_narrative_claim_produces_no_evidence_and_is_rejected(tmp_path, ts):
    result = _run(tmp_path, "quiet.py", "print('all good')\n", execution_id="verification done")

    with pytest.raises(InvalidEvidenceError) as excinfo:
        verify_execution("seek-work", result, "exit-0", ts)
    assert excinfo.value.code == "EVIDENCE_MISSING"
    assert not can_claim_complete("seek-work", evidence_records("seek-work", result, "atlas", ts))


def test_no_declared_artefacts_still_verifies_the_execution_outcome(tmp_path, ts):
    result = _run(tmp_path, "emit.py", PASS_SCRIPT)

    assert result.artefacts == ()
    assert verify_execution("seek-work", result, "exit-0", ts).status is VerificationStatus.PASS
    source = LocalExecutionSource([result])
    assert source.tool_execution_outcome("exec-1") == "exit-0"
    assert source.tool_execution_outcome("exec-404") is None
    assert source.artifact_exists("result.txt", "0" * 64) is False
    assert source.commit_exists("panel-parade/Control-Plane", "0" * 40) is False
    assert source.test_result_passing("run-1") is False
    assert source.document_revision_exists("doc", "rev-1") is False


def test_artefact_and_execution_checks_are_fail_closed(tmp_path, ts):
    from verification.checks import Check, verify

    result = _run(tmp_path, "emit.py", PASS_SCRIPT, artefacts=("result.txt",))
    records = evidence_records("seek-work", result, "atlas", ts)
    artefact_id = records[1].evidence_id

    # Only declared artefacts become checks; an undeclared path is not invented.
    declared = verify_execution("seek-work", result, "exit-0", ts,
                                artefact_paths=("result.txt",))
    assert declared.status is VerificationStatus.PASS

    unchecked = verify_execution("seek-work", result, "exit-0", ts)
    assert [f.evidence_id for f in unchecked.detail] == []

    # Evidence the adapter did not actually produce never passes.
    verdict = verify("seek-work", records, [Check("artefact-absent")],
                     LocalExecutionSource([result]), ts)
    assert verdict.status is VerificationStatus.FAIL
    assert [f.reason for f in verdict.detail] == ["EVIDENCE_NOT_FOUND"]

    unverifiable = verify("seek-work", records, [Check("exec-1", "exit-0"), Check(artefact_id)],
                          LocalExecutionSource(), ts)
    assert unverifiable.status is VerificationStatus.FAIL
    assert [f.reason for f in unverifiable.detail] == ["TOOL_EXECUTION_NOT_FOUND",
                                                       "ARTIFACT_NOT_FOUND"]


def test_evidence_free_completion_claims_stay_rejected_end_to_end(world, conn, ts):
    work_id = "seek-cross-project-observations"
    state_machine = world.state_machine

    activated = state_machine.transition(work_id, "Active", Actor("atlas", "worker"),
                                        "activity:adapter-run")
    assert activated.accepted

    claim = state_machine.transition(work_id, "Claimed Complete", Actor("atlas", "worker"), ())
    assert not claim.accepted
    assert claim.reason_code == "EVIDENCE_MISSING"
    assert world.register.get(work_id).state == "Active"


def test_adapter_evidence_feeds_the_existing_verification_path(world, conn, tmp_path, ts):
    work_id = "seek-cross-project-observations"
    result = _run(tmp_path, "emit.py", PASS_SCRIPT, execution_id="exec-seek-1",
                  artefacts=("result.txt",))
    digest = result.artefacts[0].sha256

    activated = world.state_machine.transition(work_id, "Active", Actor("atlas", "worker"),
                                               "activity:adapter-run")
    assert activated.accepted
    claim = world.state_machine.transition(
        work_id, "Claimed Complete", Actor("atlas", "worker"),
        [result.execution_id, f"result.txt@sha256:{digest}"],
    )
    assert claim.accepted

    rows = conn.execute(
        "SELECT evidence_id, project_id FROM evidence_refs WHERE work_id = ? ORDER BY seq",
        (work_id,),
    ).fetchall()
    assert [row["evidence_id"] for row in rows] == [
        "activity:adapter-run", "exec-seek-1", f"result.txt@sha256:{digest}"]
    assert {row["project_id"] for row in rows} == {"seek"}

    brief = BriefCompiler(conn, ProgrammeState(conn)).compile("seek", work_id, as_of=ts)
    bundle = {entry["path"]: entry for entry in brief.payload["evidence_bundle"]}
    # The brief carries the asserted locator only; the digest travels inside its "why".
    assert bundle["result.txt"]["line_start"] is None
    assert bundle["result.txt"]["line_end"] is None
    assert digest in bundle["result.txt"]["why"]
    assert brief.payload["evidence_gap"] is False

    verdict = verify_execution(work_id, result, "exit-0", ts, artefact_paths=("result.txt",))
    assert verdict.status is VerificationStatus.PASS
    assert verdict.checked_ts == ts
    failed = verify_execution(work_id, result, "exit-1", ts)
    assert failed.status is VerificationStatus.FAIL
