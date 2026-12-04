import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from schema.db import open_programme_db
from spike.final_phase import (
    RETRY_WORK_ID,
    TARGET_TEXT,
    WORK_ID,
    complete,
    made_input_digest,
    prepare,
    prepare_followup,
)
from services.leases import ReasoningLeases
from services.programme import ProgrammeState
from services.projects import ProjectRegistry

TARGET_PATH = "docs/milestone-3-5b-scope-proof.txt"


def _workspace(tmp_path):
    root = tmp_path / "provider-workspace"
    (root / "docs").mkdir(parents=True)
    (root / "README.md").write_bytes(b"Provider workspace evidence anchor.\nSecond line.\n")
    return root


def _prepare(artifacts, workspace, now=None):
    return prepare(
        artifacts,
        provider_workspace_root=str(workspace),
        workspace_access_root=workspace,
        target_path=TARGET_PATH,
        as_of=now,
    )


def _made_outputs(artifacts, handback, *, consumed=True, provider_result=None):
    stdout_path = artifacts / "made-stdout-source.json"
    handback_path = artifacts / "made-handback-source.json"
    stdout_path.write_text(json.dumps({
        "report": {
            "lease_usage": {
                "lease_id": handback["lease_id"],
                "consumed": consumed,
                "usage": {
                    "model_calls": handback["used_calls"],
                    "wall_clock_ms": 1500 if consumed else 0,
                },
            },
            "provider_result": provider_result or {"outcome": "generated"},
        }
    }), encoding="utf-8")
    handback_path.write_text(json.dumps(handback), encoding="utf-8")
    return stdout_path, handback_path


def _handback(
    prepared, *, status="completed", verification=True, digest=None, used_calls=1
):
    work_id = prepared.get("work_id", WORK_ID)
    return {
        "transaction_id": work_id,
        "work_id": work_id,
        "lease_id": prepared["lease_id"],
        "completion_status": status,
        "verification_outcome": verification,
        "used_calls": used_calls,
        "target_path": TARGET_PATH,
        "resulting_digest": digest,
        "provider_elapsed_ms": 1500,
        "provider_result": {"outcome": "generated"},
    }


def test_prepare_registers_real_evidence_and_writes_scoped_input(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)

    result = _prepare(artifacts, workspace, now)

    payload_path = artifacts / "made-input.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    dispatch = json.loads((artifacts / "dispatch.json").read_text(encoding="utf-8"))
    assert not (artifacts / "lease-request.json").exists()
    assert payload["authorised_scope"] == {
        "workspace_root": str(workspace),
        "target_paths": [TARGET_PATH],
    }
    assert "authorised_scope" not in json.loads(payload["brief"]["canonical"])
    assert result["made_input_digest"] == dispatch["made_input_digest"]
    assert result["made_input_digest"] == made_input_digest(payload)
    assert dispatch["evidence_anchor"]["sha256"] == hashlib.sha256(
        (workspace / "README.md").read_bytes()
    ).hexdigest()
    assert dispatch["evidence_anchor"]["locator"].startswith("README.md#L1-L2@sha256:")
    assert dispatch["evidence_anchor"]["t1_audit_id"] > 0
    assert dispatch["workspace_mapping_verified"] is True
    assert dispatch["target_existed_at_prepare"] is False
    assert dispatch["target_parent_existed_at_prepare"] is True
    assert payload["brief"]["bundle_id"] == result["brief_bundle_id"]
    assert result["restart_resumed_same_lease"] is True
    (workspace / TARGET_PATH).write_bytes(TARGET_TEXT)
    criterion = json.loads(payload["brief"]["canonical"])["done_criterion"]
    command = criterion.split("| verify: ", 1)[1].split(" | expect:", 1)[0]
    verified = subprocess.run(command, cwd=workspace, shell=True, capture_output=True, text=True)
    assert verified.returncode == 0, verified.stderr


def test_complete_verifies_scoped_target_writes_back_and_closes_lease(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    target = workspace / TARGET_PATH
    target.write_bytes(TARGET_TEXT)
    result_digest = hashlib.sha256(TARGET_TEXT).hexdigest()
    handback = _handback(prepared, digest=result_digest)
    stdout_path, handback_path = _made_outputs(artifacts, handback)

    result = complete(
        artifacts, stdout_path, handback_path, workspace_access_root=workspace
    )

    assert result["made_acceptance"]["consumed"] is True
    assert result["provider_result"] == {"outcome": "generated"}
    assert len(result["made_stdout_sha256"]) == 64
    assert len(result["made_handback_sha256"]) == 64
    assert result["target_verification"]["passed"] is True
    assert result["final_state"] == "Complete"
    assert result["lease_usage_before"]["used_calls"] == 0
    assert result["lease_usage_after"]["used_calls"] == 1
    assert result["lease_usage_after"]["used_ms"] == 1500
    assert result["lease_release"]["outcome"] == "completed"
    assert result["registry_after"]["work_item"]["state"] == "Complete"
    assert result["registry_after"]["verification_results"][0]["status"] == "pass"


def test_complete_accepts_verified_wsl_driver_result_and_records_driver_path_failure(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    (workspace / TARGET_PATH).write_bytes(TARGET_TEXT)
    stdout = {
        "brief_conversions": [
            "unwrap-lease-envelope",
            "parse-canonical-json",
            "rename-schema-to-schema_version",
            "encode-evidence_gap-boolean-to-text-marker",
        ],
        "brief_input_form": "cp-lease-envelope",
        "brief_digest": "cb35c2f4638c6d66619689bcc5e95312a4e89f48b0c4799e27cd507bf72f1556",
        "brief_source_bundle_id": json.loads(
            (artifacts / "made-input.json").read_text(encoding="utf-8")
        )["brief"]["bundle_id"],
        "edits_applied": [TARGET_PATH],
        "edits_rejected": [],
        "handback": {
            "lease_id": prepared["lease_id"],
            "lease_outcome": "completed",
            "queue_state": "succeeded",
        },
        "lease_id": prepared["lease_id"],
        "provider_elapsed_ms": 17365,
        "provider_outcome": "generated",
        "provider_timeout_ms": 120000,
        "reply_matches_request": True,
        "request_brief_sha256": "cb35c2f4638c6d66619689bcc5e95312a4e89f48b0c4799e27cd507bf72f1556",
        "work_id": prepared["work_id"],
        "verification": {
            "detail": "FileNotFoundError",
            "returncode": None,
            "verified": False,
        },
    }
    stdout_path = artifacts / "made-stdout-source.json"
    stdout_path.write_text(json.dumps(stdout), encoding="utf-8")
    handback = _handback(
        prepared,
        digest=hashlib.sha256(TARGET_TEXT).hexdigest(),
        used_calls=1,
    )
    handback["provider_elapsed_ms"] = 17365
    handback.pop("provider_result")
    handback_path = artifacts / "made-handback-source.json"
    handback_path.write_text(json.dumps(handback), encoding="utf-8")

    result = complete(
        artifacts, stdout_path, handback_path, workspace_access_root=workspace
    )

    assert result["made_acceptance"]["usage"] == {
        "model_calls": 1,
        "wall_clock_ms": 17365,
    }
    assert result["provider_result"] == {
        "outcome": "generated",
        "error_code": None,
    }
    assert result["made_driver_verification"]["verified"] is False
    assert result["made_brief_conversions"] == stdout["brief_conversions"]
    assert result["target_verification"]["passed"] is True
    assert result["final_state"] == "Complete"
    assert result["lease_release"]["outcome"] == "completed"


def test_complete_records_failed_verification_and_does_not_complete(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    target = workspace / TARGET_PATH
    target.write_bytes(b"Unexpected provider content.\n")
    handback = _handback(prepared, digest=hashlib.sha256(TARGET_TEXT).hexdigest())
    stdout_path, handback_path = _made_outputs(artifacts, handback)

    result = complete(
        artifacts, stdout_path, handback_path, workspace_access_root=workspace
    )

    assert result["final_state"] == "Claimed Complete"
    assert result["registry_after"]["verification_results"][0]["status"] == "fail"
    assert result["lease_release"]["outcome"] == "failed"
    assert result["target_verification"]["passed"] is False


def test_complete_rejects_modified_dispatch_envelope(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    payload_path = artifacts / "made-input.json"
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    payload["authorised_scope"]["target_paths"] = ["docs/other.txt"]
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    stdout_path, handback_path = _made_outputs(
        artifacts, _handback(prepared, digest=hashlib.sha256(TARGET_TEXT).hexdigest())
    )

    with pytest.raises(ValueError, match="digest changed"):
        complete(artifacts, stdout_path, handback_path, workspace_access_root=workspace)

    conn = open_programme_db(str(artifacts / "lifecycle.db"))
    try:
        active = conn.execute(
            "SELECT lease_id FROM reasoning_leases WHERE released_at IS NULL"
        ).fetchone()
        assert active["lease_id"] == prepared["lease_id"]
    finally:
        conn.close()


def test_complete_rejects_target_outside_authorised_scope(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    handback = _handback(prepared, digest=hashlib.sha256(TARGET_TEXT).hexdigest())
    handback["target_path"] = "docs/other.txt"
    stdout_path, handback_path = _made_outputs(artifacts, handback)

    with pytest.raises(ValueError, match="outside the CP authorised_scope"):
        complete(artifacts, stdout_path, handback_path, workspace_access_root=workspace)


def test_complete_rejects_changed_registered_evidence_anchor(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    (workspace / "README.md").write_bytes(b"Changed after the CP grant.\n")
    target = workspace / TARGET_PATH
    target.write_bytes(TARGET_TEXT)
    handback = _handback(prepared, digest=hashlib.sha256(TARGET_TEXT).hexdigest())
    stdout_path, handback_path = _made_outputs(artifacts, handback)

    with pytest.raises(ValueError, match="registered evidence anchor changed"):
        complete(artifacts, stdout_path, handback_path, workspace_access_root=workspace)


def test_prepare_followup_registers_new_work_in_same_database_with_fresh_evidence(tmp_path):
    workspace = _workspace(tmp_path)
    original_artifacts = tmp_path / "original"
    original = _prepare(original_artifacts, workspace, datetime.now(timezone.utc))
    database_path = Path(original["db_path"])
    conn = open_programme_db(str(database_path))
    try:
        leases = ReasoningLeases(conn, ProjectRegistry(conn), ProgrammeState(conn))
        leases.release(original["lease_id"], "blocked")
    finally:
        conn.close()

    followup_artifacts = tmp_path / "followup"
    result = prepare_followup(
        followup_artifacts,
        database_path,
        provider_workspace_root=str(workspace),
        workspace_access_root=workspace,
        target_path=TARGET_PATH,
    )

    assert result["db_path"] == str(database_path)
    assert result["lease_id"].endswith("-1")
    assert result["restart_resumed_same_lease"] is True
    payload = json.loads((followup_artifacts / "made-input.json").read_text())
    assert payload["lease"]["work_id"] == RETRY_WORK_ID
    assert payload["lease"]["budget_ms"] == 1_800_000
    assert payload["authorised_scope"]["target_paths"] == [TARGET_PATH]
    assert payload["authorised_scope"]["workspace_root"] == str(workspace)
    conn = open_programme_db(str(database_path))
    try:
        history = {
            row["work_id"]: row["outcome"]
            for row in conn.execute(
                "SELECT work_id, outcome FROM reasoning_leases ORDER BY granted_at"
            )
        }
        assert history[WORK_ID] == "blocked"
        assert history[RETRY_WORK_ID] is None
        evidence = conn.execute(
            "SELECT evidence_id FROM evidence_refs WHERE work_id = ?",
            (RETRY_WORK_ID,),
        ).fetchone()
        assert evidence is not None
        assert evidence["evidence_id"] == result["evidence_locator"]
    finally:
        conn.close()
    stdout_path = followup_artifacts / "made-stdout-source.json"
    stdout_path.write_text(json.dumps({
        "error": "DispatchAuthorizationError",
        "detail": "authorised workspace root cannot be resolved",
    }), encoding="utf-8")
    handback = _handback(
        result, status="blocked", verification=False, used_calls=0
    )
    handback["resulting_digest"] = None
    handback_path = followup_artifacts / "made-handback-source.json"
    handback_path.write_text(json.dumps(handback), encoding="utf-8")
    writeback = complete(
        followup_artifacts,
        stdout_path,
        handback_path,
        workspace_access_root=workspace,
        database_path=database_path,
    )
    assert writeback["lease_release"]["outcome"] == "blocked"
    conn = open_programme_db(str(database_path))
    try:
        history = {
            row["work_id"]: row["outcome"]
            for row in conn.execute(
                "SELECT work_id, outcome FROM reasoning_leases ORDER BY granted_at"
            )
        }
        assert history == {WORK_ID: "blocked", RETRY_WORK_ID: "blocked"}
    finally:
        conn.close()


def test_complete_closes_explicit_made_rejection_without_usage(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    handback = _handback(
        prepared, status="failed", verification=False, used_calls=0
    )
    stdout_path, handback_path = _made_outputs(
        artifacts, handback, consumed=False, provider_result={"outcome": "rejected"}
    )

    result = complete(
        artifacts, stdout_path, handback_path, workspace_access_root=workspace
    )

    assert result["made_acceptance"]["consumed"] is False
    assert result["final_state"] == "Active"
    assert result["lease_usage_after"]["used_calls"] == 0
    assert result["lease_release"]["outcome"] == "failed"


def test_complete_records_made_workspace_authorization_rejection(tmp_path):
    artifacts = tmp_path / "artifacts"
    workspace = _workspace(tmp_path)
    prepared = _prepare(artifacts, workspace, datetime.now(timezone.utc))
    stdout_path = artifacts / "made-stdout-source.json"
    stdout_path.write_text(json.dumps({
        "error": "DispatchAuthorizationError",
        "detail": "authorised workspace root cannot be resolved",
    }), encoding="utf-8")
    handback = _handback(
        prepared, status="blocked", verification=False, used_calls=0
    )
    handback["resulting_digest"] = None
    handback_path = artifacts / "made-handback-source.json"
    handback_path.write_text(json.dumps(handback), encoding="utf-8")

    result = complete(
        artifacts, stdout_path, handback_path, workspace_access_root=workspace
    )

    assert result["dispatch_rejection"] == {
        "error": "DispatchAuthorizationError",
        "detail": "authorised workspace root cannot be resolved",
    }
    assert result["target_verification"]["exists"] is False
    assert result["lease_usage_after"]["used_calls"] == 0
    assert result["lease_usage_after"]["used_ms"] == 0
    assert result["lease_release"]["outcome"] == "blocked"
