"""Test-only final lease lifecycle phase for the one-slot spike."""

from __future__ import annotations

import argparse
import hashlib
import json
import ntpath
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from pathlib import PurePosixPath
from typing import Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from briefs.compiler import BriefCompiler  # noqa: E402
from schema.db import open_programme_db  # noqa: E402
from services.leases import Lease, ReasoningLeases  # noqa: E402
from services.programme import ProgrammeState  # noqa: E402
from services.projects import ProjectRegistry  # noqa: E402
from services.register import Register  # noqa: E402
from services.state_machine import Actor, StateMachine  # noqa: E402
from verification.evidence import (  # noqa: E402
    CheckFailure,
    EvidenceType,
    VerificationResult,
    VerificationStatus,
)

PROVIDER_ID = "strata"
PROJECT_ID = "seek"
WORK_ID = "seek-milestone-35b-scope-proof-01"
WORKER_ID = "made-runtime"
TARGET_TEXT = b"Milestone 3.5b scoped dispatch verified.\n"
LEASE_BUDGET_CALLS = 6
LEASE_BUDGET_MS = 1_200_000
RETRY_LEASE_BUDGET_MS = 1_800_000
PROVIDER_TIMEOUT_MS = 120_000
PROVIDER_BASE_URL = "http://127.0.0.1:47831/v1"
EVIDENCE_ANCHOR = "README.md"
RETRY_WORK_ID = "seek-milestone-35b-scope-proof-02"
_TARGET_TOKEN = re.compile(r"`([^`]+)`")
_TARGET_ACTION = re.compile(r"\b(?:create|edit|modify|update|write)\s+(?:only\s+)?$", re.I)


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")


def _append_event(path: Path, event: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(event, sort_keys=True) + "\n")


def _new_services(conn):
    projects = ProjectRegistry(conn)
    programme = ProgrammeState(conn)
    return programme, ReasoningLeases(conn, projects, programme)


def _canonical_workspace_root(repo_path: str) -> str:
    if not isinstance(repo_path, str) or not repo_path.strip():
        raise ValueError("project repo_path must be an absolute workspace path")
    if posixpath.isabs(repo_path):
        if ".." in repo_path.split("/"):
            raise ValueError("project repo_path must not contain parent traversal")
        return posixpath.normpath(repo_path)
    if ntpath.isabs(repo_path):
        if ".." in repo_path.replace("/", "\\").split("\\"):
            raise ValueError("project repo_path must not contain parent traversal")
        return ntpath.normpath(repo_path)
    raise ValueError("project repo_path must be an absolute workspace path")


def _declared_target_paths(done_criterion: str) -> list[str]:
    task_text = done_criterion.split("| verify:", 1)[0]
    targets = []
    for match in _TARGET_TOKEN.finditer(task_text):
        candidate = match.group(1).strip()
        prefix = task_text[:match.start()]
        looks_like_target = (
            "/" in candidate
            or "\\" in candidate
            or bool(posixpath.splitext(candidate)[1])
            or bool(_TARGET_ACTION.search(prefix))
        )
        if not looks_like_target:
            continue
        if (not candidate or any(char.isspace() for char in candidate)
                or "\x00" in candidate or ntpath.splitdrive(candidate)[0]
                or candidate.startswith(("/", "\\"))):
            raise ValueError(f"work item target must be workspace-relative: {candidate!r}")
        normalized = posixpath.normpath(candidate.replace("\\", "/"))
        if normalized in ("", ".", "..") or normalized.startswith("../"):
            raise ValueError(f"work item target escapes its workspace: {candidate!r}")
        targets.append(normalized)
    if not targets:
        raise ValueError("work item done_criterion must declare a target path")
    return sorted(set(targets))


def authorised_scope(conn, lease: Lease) -> dict:
    """Derive the provider edit boundary from the CP project and work register."""
    project = ProjectRegistry(conn).get(lease.project_id)
    if project is None:
        raise ValueError(f"project is not registered: {lease.project_id}")
    item = Register(conn).get(lease.work_id)
    if item is None or item.project_id != lease.project_id:
        raise ValueError("lease work item does not belong to its registered project")
    return {
        "workspace_root": _canonical_workspace_root(project.repo_path),
        "target_paths": _declared_target_paths(item.done_criterion),
    }


def build_made_input(conn, lease: Lease, brief: Brief) -> dict:
    """Package one CP lease/brief and its separately declared authorised scope."""
    persisted = ReasoningLeases(
        conn, ProjectRegistry(conn), ProgrammeState(conn)
    ).get(lease.lease_id)
    if persisted is None or persisted != lease or persisted.released_at is not None:
        raise ValueError("MADE input requires the exact active Control Plane lease")
    if (brief.payload.get("project_id") != lease.project_id
            or brief.payload.get("work_id") != lease.work_id):
        raise ValueError("MADE input brief does not match the Control Plane lease")
    if (brief.payload.get("evidence_gap") is not False
            or not brief.payload.get("evidence_bundle")):
        raise ValueError("MADE input brief requires a non-empty evidence bundle")
    if json.loads(brief.canonical) != brief.payload:
        raise ValueError("MADE input brief canonical text does not match its payload")
    if hashlib.sha256(brief.canonical.encode("utf-8")).hexdigest() != brief.bundle_id:
        raise ValueError("MADE input brief bundle_id does not match its canonical bytes")
    return {
        "lease": asdict(lease),
        "brief": {
            "bundle_id": brief.bundle_id,
            "byte_count": brief.byte_count,
            "canonical": brief.canonical,
        },
        "authorised_scope": authorised_scope(conn, lease),
    }


def made_input_digest(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _workspace_access_root(provider_workspace_root: str, access_root: Path) -> Path:
    provider_root = _canonical_workspace_root(provider_workspace_root)
    access = Path(access_root)
    if not access.is_absolute():
        raise ValueError("workspace access path must be absolute")
    resolved = access.resolve(strict=True)
    if not resolved.is_dir():
        raise ValueError("workspace access path must be a directory")

    if posixpath.isabs(provider_root) and os.name == "nt":
        expected = ntpath.normcase(ntpath.normpath(
            r"\\wsl.localhost\Ubuntu-24.04" + provider_root.replace("/", "\\")
        ))
        actual = ntpath.normcase(ntpath.normpath(str(resolved)))
        if actual != expected:
            raise ValueError("workspace access path does not map to the registered WSL root")
    elif ntpath.isabs(provider_root):
        expected = ntpath.normcase(ntpath.normpath(provider_root))
        actual = ntpath.normcase(ntpath.normpath(str(resolved)))
        if actual != expected:
            raise ValueError("workspace access path does not match the registered root")
    elif posixpath.normpath(str(resolved)) != provider_root:
        raise ValueError("workspace access path does not match the registered root")
    return resolved


def _workspace_file(root: Path, relative_path: str, *, must_exist: bool) -> Path:
    candidate = PurePosixPath(relative_path.replace("\\", "/"))
    if candidate.is_absolute() or any(part in ("", ".", "..") for part in candidate.parts):
        raise ValueError(f"workspace path must be normalized and relative: {relative_path!r}")
    path = root.joinpath(*candidate.parts)
    resolved = path.resolve(strict=must_exist)
    boundary = resolved if must_exist else resolved.parent
    try:
        common = Path(os.path.commonpath((str(root), str(boundary))))
    except ValueError as exc:
        raise ValueError("workspace path is outside the registered root") from exc
    if os.path.normcase(str(common)) != os.path.normcase(str(root)):
        raise ValueError("workspace path is outside the registered root")
    if must_exist and not resolved.is_file():
        raise ValueError(f"workspace evidence is not a file: {relative_path}")
    if not must_exist and not resolved.parent.is_dir():
        raise ValueError(f"workspace target parent does not exist: {relative_path}")
    return resolved


def _done_criterion(target_path: str) -> str:
    command = (
        "python -c \"from pathlib import Path; "
        f"assert Path('{target_path}').read_bytes() == "
        "b'Milestone 3.5b scoped dispatch verified.\\n'\""
    )
    return (
        f"Create only `{target_path}` with the exact line "
        "Milestone 3.5b scoped dispatch verified. "
        f"| verify: {command} | expect: exit 0"
    )


def _registry_snapshot(conn, project_id: str, work_id: str, lease_id: str) -> dict:
    project = ProjectRegistry(conn).get(project_id)
    item = Register(conn).get(work_id)
    lease = ReasoningLeases(
        conn, ProjectRegistry(conn), ProgrammeState(conn)
    ).get(lease_id)
    if project is None or item is None or lease is None:
        raise AssertionError("registry snapshot is missing a project, work item, or lease")
    audit = [
        dict(row) for row in conn.execute(
            "SELECT audit_id, event_type, old_state, new_state, actor, timestamp "
            "FROM audit_log WHERE work_id = ? ORDER BY audit_id", (work_id,)
        )
    ]
    verifications = [
        dict(row) for row in conn.execute(
            "SELECT audit_id, status, checked_ts, checked_evidence_json "
            "FROM verification_results WHERE work_id = ? ORDER BY audit_id", (work_id,)
        )
    ]
    return {
        "project": asdict(project),
        "work_item": asdict(item),
        "lease": asdict(lease),
        "audit": audit,
        "verification_results": verifications,
    }


def _verification_result_json(result: Optional[VerificationResult]) -> Optional[dict]:
    if result is None:
        return None
    return {
        "status": result.status.value,
        "checked_ts": result.checked_ts.isoformat(),
        "checked_evidence": list(result.checked_evidence),
        "detail": [
            {
                "evidence_id": failure.evidence_id,
                "type": failure.type.value if failure.type is not None else None,
                "reason": failure.reason,
            }
            for failure in result.detail
        ],
    }


def _git_value(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=Path(__file__).resolve().parents[2], text=True
    ).strip()


def prepare(
    artifacts_dir: Path,
    *,
    provider_workspace_root: str,
    workspace_access_root: Path,
    target_path: str,
    as_of: Optional[datetime] = None,
) -> dict:
    """Register real workspace evidence, grant one lease, and persist the scoped MADE input."""
    artifacts_dir = Path(artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    db_path = artifacts_dir / "lifecycle.db"
    if db_path.exists():
        raise FileExistsError(f"refusing to overwrite disposable database: {db_path}")

    canonical_root = _canonical_workspace_root(provider_workspace_root)
    access_root = _workspace_access_root(canonical_root, workspace_access_root)
    normalized_targets = _declared_target_paths(_done_criterion(target_path))
    if normalized_targets != [target_path]:
        raise ValueError("target_path must already be normalized")
    target_file = _workspace_file(access_root, target_path, must_exist=False)
    if target_file.exists():
        raise FileExistsError(f"refusing to overwrite provider target: {target_path}")
    anchor_file = _workspace_file(access_root, EVIDENCE_ANCHOR, must_exist=True)
    anchor_bytes = anchor_file.read_bytes()
    if not anchor_bytes:
        raise ValueError("evidence anchor is empty")
    anchor_digest = hashlib.sha256(anchor_bytes).hexdigest()
    anchor_lines = len(anchor_bytes.splitlines())
    if not anchor_lines:
        raise ValueError("evidence anchor has no lines")
    evidence_locator = (
        f"{EVIDENCE_ANCHOR}#L1-L{anchor_lines}@sha256:{anchor_digest}"
    )
    now = as_of or datetime.now(timezone.utc)
    criterion = _done_criterion(target_path)

    conn = open_programme_db(str(db_path))
    try:
        projects = ProjectRegistry(conn)
        programme = ProgrammeState(conn)
        leases = ReasoningLeases(conn, projects, programme)
        register = Register(conn)
        projects.register(
            PROJECT_ID,
            "intent://seek/milestone-3-5b-scope-proof",
            canonical_root,
            created_at=now.isoformat(),
        )
        projects.attest(PROJECT_ID, at=now.isoformat())
        register.create(
            WORK_ID,
            PROJECT_ID,
            criterion,
            "control-plane-milestone-3-5b",
            assigned_to=WORKER_ID,
            item_type="Execution",
            work_type="document",
            reasoning_class="large",
            estimated_cost_ms=LEASE_BUDGET_MS,
        )
        activated = StateMachine(conn).transition(
            WORK_ID,
            "Active",
            Actor(WORKER_ID, "worker"),
            [evidence_locator],
        )
        if not activated.accepted:
            raise RuntimeError(f"could not activate scoped work item: {activated}")
        lease = leases.grant(
            provider_id=PROVIDER_ID,
            as_of=now,
            budget_calls=LEASE_BUDGET_CALLS,
            budget_ms=LEASE_BUDGET_MS,
        )
        if lease.project_id != PROJECT_ID or lease.work_id != WORK_ID:
            raise AssertionError("the scoped work item did not receive the CP lease")
        brief = BriefCompiler(conn, programme).compile(PROJECT_ID, WORK_ID, as_of=now)
        payload = build_made_input(conn, lease, brief)
        payload_path = artifacts_dir / "made-input.json"
        _write_json(payload_path, payload)
        payload_digest = made_input_digest(payload)
        payload_bytes = payload_path.read_bytes()
        dispatch = {
            "made_input_path": payload_path.name,
            "made_input_digest": payload_digest,
            "made_input_file_bytes": len(payload_bytes),
            "made_input_file_sha256": hashlib.sha256(payload_bytes).hexdigest(),
            "workspace_root": payload["authorised_scope"]["workspace_root"],
            "target_paths": payload["authorised_scope"]["target_paths"],
            "lease_id": lease.lease_id,
            "brief_bundle_id": brief.bundle_id,
            "evidence_anchor": {
                "locator": evidence_locator,
                "bytes": len(anchor_bytes),
                "sha256": anchor_digest,
                "line_count": anchor_lines,
                "t1_audit_id": activated.audit_id,
            },
            "workspace_mapping_verified": True,
            "target_existed_at_prepare": False,
            "target_parent_existed_at_prepare": target_file.parent.is_dir(),
            "provider_base_url": PROVIDER_BASE_URL,
            "timeout_ms": PROVIDER_TIMEOUT_MS,
            "project_attested_at": projects.get(PROJECT_ID).last_attested_at,
            "prepared_at": now.isoformat(),
        }
        _write_json(artifacts_dir / "dispatch.json", dispatch)
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "scoped_lease_granted",
            "at": now.isoformat(),
            "lease": asdict(lease),
            "evidence_locator": evidence_locator,
            "made_input_digest": payload_digest,
        })
    finally:
        conn.close()

    restarted = open_programme_db(str(db_path))
    try:
        programme, leases = _new_services(restarted)
        resumed = leases.active()
        if resumed is None or asdict(resumed) != asdict(lease):
            raise AssertionError("the CP lease did not survive the restart")
        resumed_brief = BriefCompiler(restarted, programme).compile(
            resumed.project_id, resumed.work_id, as_of=resumed.granted_at
        )
        resumed_payload = build_made_input(restarted, resumed, resumed_brief)
        if (resumed_brief.bundle_id != brief.bundle_id
                or made_input_digest(resumed_payload) != payload_digest):
            raise AssertionError("the scoped CP payload changed across the restart")
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "restart_resumed_same_scoped_lease_and_payload",
            "at": datetime.now(timezone.utc).isoformat(),
            "lease_id": resumed.lease_id,
            "brief_bundle_id": resumed_brief.bundle_id,
            "made_input_digest": payload_digest,
        })
    finally:
        restarted.close()

    return {
        "db_path": str(db_path),
        "made_input_path": str(artifacts_dir / "made-input.json"),
        "made_input_digest": payload_digest,
        "lease_id": lease.lease_id,
        "work_id": WORK_ID,
        "brief_bundle_id": brief.bundle_id,
        "workspace_root": canonical_root,
        "target_paths": normalized_targets,
        "restart_resumed_same_lease": True,
    }


def prepare_followup(
    artifacts_dir: Path,
    database_path: Path,
    *,
    provider_workspace_root: str,
    workspace_access_root: Path,
    target_path: str,
    as_of: Optional[datetime] = None,
) -> dict:
    """Register a distinct work item and grant it in the existing lifecycle database."""
    artifacts_dir = Path(artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    database_path = Path(database_path)
    if not database_path.is_file():
        raise FileNotFoundError(f"existing lifecycle database not found: {database_path}")
    if any((artifacts_dir / name).exists() for name in (
        "made-input.json", "dispatch.json", "lifecycle.jsonl"
    )):
        raise FileExistsError(f"refusing to overwrite follow-up evidence: {artifacts_dir}")

    canonical_root = _canonical_workspace_root(provider_workspace_root)
    access_root = _workspace_access_root(canonical_root, workspace_access_root)
    normalized_targets = _declared_target_paths(_done_criterion(target_path))
    if normalized_targets != [target_path]:
        raise ValueError("target_path must already be normalized")
    target_file = _workspace_file(access_root, target_path, must_exist=False)
    if target_file.exists():
        raise FileExistsError(f"refusing to overwrite provider target: {target_path}")
    anchor_file = _workspace_file(access_root, EVIDENCE_ANCHOR, must_exist=True)
    anchor_bytes = anchor_file.read_bytes()
    if not anchor_bytes:
        raise ValueError("evidence anchor is empty")
    anchor_digest = hashlib.sha256(anchor_bytes).hexdigest()
    anchor_lines = len(anchor_bytes.splitlines())
    if not anchor_lines:
        raise ValueError("evidence anchor has no lines")
    evidence_locator = (
        f"{EVIDENCE_ANCHOR}#L1-L{anchor_lines}@sha256:{anchor_digest}"
    )
    now = as_of or datetime.now(timezone.utc)
    criterion = _done_criterion(target_path)

    conn = open_programme_db(str(database_path))
    try:
        projects = ProjectRegistry(conn)
        project = projects.get(PROJECT_ID)
        if project is None or project.repo_path != canonical_root:
            raise ValueError("follow-up workspace must match the registered project path")
        programme = ProgrammeState(conn)
        leases = ReasoningLeases(conn, projects, programme)
        register = Register(conn)
        if register.get(RETRY_WORK_ID) is not None:
            raise ValueError(f"follow-up work item already exists: {RETRY_WORK_ID}")
        register.create(
            RETRY_WORK_ID,
            PROJECT_ID,
            criterion,
            "control-plane-milestone-3-5b",
            assigned_to=WORKER_ID,
            item_type="Execution",
            work_type="document",
            reasoning_class="large",
            estimated_cost_ms=RETRY_LEASE_BUDGET_MS,
        )
        activated = StateMachine(conn).transition(
            RETRY_WORK_ID,
            "Active",
            Actor(WORKER_ID, "worker"),
            [evidence_locator],
        )
        if not activated.accepted:
            raise RuntimeError(f"could not activate follow-up scoped work item: {activated}")
        lease = leases.grant(
            provider_id=PROVIDER_ID,
            as_of=now,
            budget_calls=LEASE_BUDGET_CALLS,
            budget_ms=RETRY_LEASE_BUDGET_MS,
        )
        if lease.project_id != PROJECT_ID or lease.work_id != RETRY_WORK_ID:
            raise AssertionError("the follow-up scoped work item did not receive the CP lease")
        brief = BriefCompiler(conn, programme).compile(PROJECT_ID, RETRY_WORK_ID, as_of=now)
        payload = build_made_input(conn, lease, brief)
        payload_path = artifacts_dir / "made-input.json"
        _write_json(payload_path, payload)
        payload_digest = made_input_digest(payload)
        payload_bytes = payload_path.read_bytes()
        dispatch = {
            "made_input_path": payload_path.name,
            "made_input_digest": payload_digest,
            "made_input_file_bytes": len(payload_bytes),
            "made_input_file_sha256": hashlib.sha256(payload_bytes).hexdigest(),
            "workspace_root": payload["authorised_scope"]["workspace_root"],
            "target_paths": payload["authorised_scope"]["target_paths"],
            "lease_id": lease.lease_id,
            "brief_bundle_id": brief.bundle_id,
            "evidence_anchor": {
                "locator": evidence_locator,
                "bytes": len(anchor_bytes),
                "sha256": anchor_digest,
                "line_count": anchor_lines,
                "t1_audit_id": activated.audit_id,
            },
            "workspace_mapping_verified": True,
            "target_existed_at_prepare": False,
            "target_parent_existed_at_prepare": target_file.parent.is_dir(),
            "provider_base_url": PROVIDER_BASE_URL,
            "timeout_ms": PROVIDER_TIMEOUT_MS,
            "project_attested_at": project.last_attested_at,
            "prepared_at": now.isoformat(),
            "prior_blocked_work_id": WORK_ID,
        }
        _write_json(artifacts_dir / "dispatch.json", dispatch)
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "followup_candidate_registered_and_lease_granted",
            "at": now.isoformat(),
            "work_id": RETRY_WORK_ID,
            "prior_blocked_work_id": WORK_ID,
            "lease": asdict(lease),
            "evidence_locator": evidence_locator,
            "t1_audit_id": activated.audit_id,
            "made_input_digest": payload_digest,
        })
    finally:
        conn.close()

    restarted = open_programme_db(str(database_path))
    try:
        programme, leases = _new_services(restarted)
        resumed = leases.active()
        if resumed is None or asdict(resumed) != asdict(lease):
            raise AssertionError("the follow-up CP lease did not survive the restart")
        resumed_brief = BriefCompiler(restarted, programme).compile(
            resumed.project_id, resumed.work_id, as_of=resumed.granted_at
        )
        resumed_payload = build_made_input(restarted, resumed, resumed_brief)
        if (resumed_brief.bundle_id != brief.bundle_id
                or made_input_digest(resumed_payload) != payload_digest):
            raise AssertionError("the follow-up scoped payload changed across restart")
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "restart_resumed_same_followup_lease_and_payload",
            "at": datetime.now(timezone.utc).isoformat(),
            "lease_id": resumed.lease_id,
            "brief_bundle_id": resumed_brief.bundle_id,
            "made_input_digest": payload_digest,
        })
    finally:
        restarted.close()

    return {
        "db_path": str(database_path),
        "made_input_path": str(payload_path),
        "made_input_digest": payload_digest,
        "lease_id": lease.lease_id,
        "work_id": RETRY_WORK_ID,
        "brief_bundle_id": brief.bundle_id,
        "workspace_root": canonical_root,
        "target_paths": normalized_targets,
        "evidence_locator": evidence_locator,
        "t1_audit_id": activated.audit_id,
        "restart_resumed_same_lease": True,
    }


def _lease_usage(stdout: dict, handback: dict) -> dict:
    if not isinstance(stdout, dict):
        raise ValueError("MADE JSON stdout must be an object")
    report = stdout.get("report", stdout)
    if (isinstance(report, dict) and "lease_usage" not in report
            and stdout.get("error") == "DispatchAuthorizationError"
            and stdout.get("detail") == "authorised workspace root cannot be resolved"
            and isinstance(handback, dict)
            and handback.get("completion_status") == "blocked"
            and handback.get("verification_outcome") is False
            and handback.get("used_calls") == 0):
        return {
            "lease_id": handback.get("lease_id"),
            "consumed": False,
            "usage": {"model_calls": 0, "wall_clock_ms": 0},
        }
    if (isinstance(report, dict) and "lease_usage" not in report
            and report.get("brief_input_form") == "cp-lease-envelope"
            and report.get("provider_outcome") == "generated"
            and isinstance(handback, dict)
            and handback.get("completion_status") == "completed"
            and handback.get("verification_outcome") is True
            and type(handback.get("used_calls")) is int
            and handback["used_calls"] > 0
            and report.get("lease_id") == handback.get("lease_id")
            and report.get("work_id") == handback.get("work_id")
            and type(report.get("provider_elapsed_ms")) is int
            and report["provider_elapsed_ms"] >= 0
            and report.get("edits_applied") == [handback.get("target_path")]
            and report.get("edits_rejected") == []
            and isinstance(report.get("handback"), dict)
            and report["handback"].get("lease_id") == handback.get("lease_id")
            and report["handback"].get("lease_outcome") == "completed"
            and report["handback"].get("queue_state") == "succeeded"):
        return {
            "lease_id": handback["lease_id"],
            "consumed": True,
            "usage": {
                "model_calls": handback["used_calls"],
                "wall_clock_ms": report["provider_elapsed_ms"],
            },
        }
    if not isinstance(report, dict) or "lease_usage" not in report:
        raise ValueError(
            "MADE JSON stdout must contain report.lease_usage, a recognized pre-dispatch "
            "rejection, or the validated WSL spike-driver result"
        )
    receipt = report["lease_usage"]
    if not isinstance(receipt, dict) or set(receipt) != {"lease_id", "consumed", "usage"}:
        raise ValueError("MADE lease_usage must contain only lease_id, consumed and usage")
    usage = receipt["usage"]
    if not isinstance(usage, dict) or set(usage) != {"model_calls", "wall_clock_ms"}:
        raise ValueError("MADE usage must contain only model_calls and wall_clock_ms")
    for field in ("model_calls", "wall_clock_ms"):
        if type(usage[field]) is not int or usage[field] < 0:
            raise ValueError(f"MADE usage.{field} must be a non-negative integer")
    if type(receipt["consumed"]) is not bool:
        raise ValueError("MADE lease_usage consumed must be boolean")
    if receipt["consumed"] is False and any(usage.values()):
        raise ValueError("MADE cannot report usage when the CP lease was not consumed")
    return receipt


def complete(
    artifacts_dir: Path,
    made_stdout_path: Path,
    handback_path: Path,
    *,
    workspace_access_root: Path,
    database_path: Optional[Path] = None,
) -> dict:
    """Verify MADE's scoped result, write it back through CP, accrue usage, and close the lease."""
    artifacts_dir = Path(artifacts_dir)
    db_path = Path(database_path) if database_path is not None else artifacts_dir / "lifecycle.db"
    payload_path = artifacts_dir / "made-input.json"
    dispatch_path = artifacts_dir / "dispatch.json"
    if not all(path.is_file() for path in (db_path, payload_path, dispatch_path)):
        raise FileNotFoundError("lifecycle database, made-input.json, and dispatch.json are required")

    raw_stdout = Path(made_stdout_path).read_text(encoding="utf-8")
    raw_handback = Path(handback_path).read_text(encoding="utf-8")
    (artifacts_dir / "made-stdout.json").write_text(
        raw_stdout, encoding="utf-8", newline="\n"
    )
    (artifacts_dir / "made-handback.json").write_text(
        raw_handback, encoding="utf-8", newline="\n"
    )
    stdout = json.loads(raw_stdout)
    handback = json.loads(raw_handback)
    receipt = _lease_usage(stdout, handback)
    stdout_report = stdout.get("report", stdout)
    dispatch = json.loads(dispatch_path.read_text(encoding="utf-8"))
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    if isinstance(stdout_report, dict) and stdout_report.get("brief_input_form") == "cp-lease-envelope":
        if stdout_report.get("brief_source_bundle_id") != payload["brief"].get("bundle_id"):
            raise ValueError("MADE response brief bundle differs from the CP envelope")
        if (stdout_report.get("brief_digest") != stdout_report.get("request_brief_sha256")
                or not isinstance(stdout_report.get("brief_digest"), str)):
            raise ValueError("MADE request brief digest is missing or inconsistent")
        if stdout_report.get("provider_timeout_ms") != dispatch["timeout_ms"]:
            raise ValueError("MADE provider timeout differs from the CP dispatch declaration")
        if stdout_report.get("reply_matches_request") is not True:
            raise ValueError("MADE response did not confirm the provider reply matched the request")
    payload_bytes = payload_path.read_bytes()
    payload_digest = made_input_digest(payload)
    if payload_digest != dispatch["made_input_digest"]:
        raise ValueError("MADE input digest changed after Control Plane preparation")
    if hashlib.sha256(payload_bytes).hexdigest() != dispatch["made_input_file_sha256"]:
        raise ValueError("MADE input file bytes changed after Control Plane preparation")
    expected_lease = payload.get("lease")
    if not isinstance(expected_lease, dict):
        raise ValueError("MADE input has no lease object")
    if receipt["lease_id"] != expected_lease.get("lease_id"):
        raise ValueError("MADE returned a different lease_id from the CP-granted lease")
    required_handback = {
        "transaction_id",
        "work_id",
        "lease_id",
        "completion_status",
        "verification_outcome",
        "used_calls",
        "target_path",
    }
    if not isinstance(handback, dict) or not required_handback.issubset(handback):
        raise ValueError("MADE handback is missing required completion fields")
    if (handback["work_id"] != expected_lease["work_id"]
            or handback["transaction_id"] != expected_lease["work_id"]
            or handback["lease_id"] != expected_lease["lease_id"]):
        raise ValueError("MADE handback identity differs from the CP lease")
    if handback["completion_status"] not in ("completed", "failed", "blocked"):
        raise ValueError("MADE completion_status must be completed, failed, or blocked")
    if type(handback["verification_outcome"]) is not bool:
        raise ValueError("MADE verification_outcome must be boolean")
    if type(handback["used_calls"]) is not int or handback["used_calls"] < 0:
        raise ValueError("MADE used_calls must be a non-negative integer")
    if handback["used_calls"] != receipt["usage"]["model_calls"]:
        raise ValueError("MADE handback and lease receipt disagree on used_calls")
    scope = payload.get("authorised_scope")
    if not isinstance(scope, dict):
        raise ValueError("MADE input has no CP authorised_scope")
    targets = scope.get("target_paths")
    if not isinstance(targets, list) or handback["target_path"] not in targets:
        raise ValueError("MADE target_path is outside the CP authorised_scope")
    if handback["completion_status"] == "completed":
        if not isinstance(handback.get("resulting_digest"), str):
            raise ValueError("completed MADE handback requires resulting_digest")
        if not re.fullmatch(r"[0-9a-f]{64}", handback["resulting_digest"]):
            raise ValueError("MADE resulting_digest must be a lowercase SHA-256 digest")

    received_at = datetime.now(timezone.utc)
    conn = open_programme_db(str(db_path))
    try:
        programme, leases = _new_services(conn)
        register = Register(conn)
        projects = ProjectRegistry(conn)
        active = leases.active()
        if active is None or asdict(active) != expected_lease:
            raise AssertionError("persisted active lease differs from the scoped MADE input")
        if datetime.fromisoformat(active.deadline) <= received_at:
            raise RuntimeError("CP lease expired before MADE's handback was applied")
        resumed_brief = BriefCompiler(conn, programme).compile(
            active.project_id, active.work_id, as_of=active.granted_at
        )
        rebuilt_payload = build_made_input(conn, active, resumed_brief)
        if (resumed_brief.bundle_id != payload["brief"]["bundle_id"]
                or made_input_digest(rebuilt_payload) != payload_digest):
            raise AssertionError("persisted CP state no longer reproduces made-input.json")
        before = _registry_snapshot(conn, active.project_id, active.work_id, active.lease_id)
        access_root = _workspace_access_root(
            scope["workspace_root"], workspace_access_root
        )
        anchor_file = _workspace_file(access_root, EVIDENCE_ANCHOR, must_exist=True)
        anchor_bytes = anchor_file.read_bytes()
        anchor_digest = hashlib.sha256(anchor_bytes).hexdigest()
        expected_anchor = dispatch["evidence_anchor"]
        if (len(anchor_bytes) != expected_anchor["bytes"]
                or anchor_digest != expected_anchor["sha256"]):
            raise ValueError("registered evidence anchor changed after CP preparation")
        target_file = _workspace_file(
            access_root, handback["target_path"], must_exist=False
        )
        target_exists = target_file.is_file()
        target_bytes = target_file.read_bytes() if target_exists else b""
        target_digest = hashlib.sha256(target_bytes).hexdigest() if target_exists else None
        target_locator = (
            f"{handback['target_path']}#L1-L1@sha256:{target_digest}"
            if target_digest is not None else None
        )
        verification_passed = (
            handback["completion_status"] == "completed"
            and handback["verification_outcome"] is True
            and target_digest == handback.get("resulting_digest")
            and target_bytes == TARGET_TEXT
        )
        machine = StateMachine(conn)
        failure_result = None
        pass_result = None
        if handback["completion_status"] == "completed" and target_exists:
            claimed = machine.transition(
                active.work_id,
                "Claimed Complete",
                Actor(WORKER_ID, "worker"),
                [target_locator],
            )
            if not claimed.accepted:
                raise AssertionError(f"CP rejected MADE's completion claim: {claimed}")
            if verification_passed:
                checked_at = datetime.now(timezone.utc)
                pass_result = VerificationResult(
                    VerificationStatus.PASS,
                    checked_at,
                    checked_evidence=(target_locator,),
                )
                completed = machine.transition(
                    active.work_id,
                    "Complete",
                    Actor("control-plane-verifier", "verifier"),
                    [target_locator],
                    verification=pass_result,
                )
                if not completed.accepted:
                    raise AssertionError(f"CP rejected the passing verification: {completed}")
            else:
                checked_at = datetime.now(timezone.utc)
                failure_result = VerificationResult(
                    VerificationStatus.FAIL,
                    checked_at,
                    (CheckFailure(
                        target_locator,
                        EvidenceType.ARTIFACT,
                        "Provider result, target digest, or exact target content did not verify",
                    ),),
                    (target_locator,),
                )
                recorded = machine.verification_failed(
                    active.work_id,
                    Actor("control-plane-verifier", "verifier"),
                    [target_locator],
                    verification=failure_result,
                )
                if not recorded.accepted:
                    raise AssertionError(f"CP could not record failed verification: {recorded}")

        usage = receipt["usage"]
        over_budget = (
            usage["model_calls"] > active.budget_calls
            or usage["wall_clock_ms"] > active.budget_ms
        )
        accrued = leases.accrue(
            active.lease_id,
            calls=usage["model_calls"],
            ms=usage["wall_clock_ms"],
        )
        if over_budget:
            outcome = "over_budget"
        elif verification_passed and register.get(active.work_id).state == "Complete":
            outcome = "completed"
        elif handback["completion_status"] == "blocked":
            outcome = "blocked"
        else:
            outcome = "failed"
        released = leases.release(active.lease_id, outcome, as_of=received_at)
        after = _registry_snapshot(conn, active.project_id, active.work_id, active.lease_id)
        writeback = {
            "received_at": received_at.isoformat(),
            "made_input_digest": payload_digest,
            "made_acceptance": receipt,
            "provider_result": (
                handback.get("provider_result")
                if handback.get("provider_result") is not None
                else stdout_report.get("provider_result")
                if isinstance(stdout_report, dict) else None
            ) or (
                {
                    "outcome": stdout_report["provider_outcome"],
                    "error_code": stdout_report.get("provider_error_code"),
                }
                if isinstance(stdout_report, dict)
                and "provider_outcome" in stdout_report else None
            ),
            "made_brief_conversions": (
                stdout_report.get("brief_conversions")
                if isinstance(stdout_report, dict) else None
            ),
            "made_driver_verification": (
                stdout_report.get("verification")
                if isinstance(stdout_report, dict) else None
            ),
            "dispatch_rejection": (
                {"error": stdout["error"], "detail": stdout["detail"]}
                if stdout.get("error") == "DispatchAuthorizationError" else None
            ),
            "evidence_anchor_verified_after_dispatch": {
                "path": EVIDENCE_ANCHOR,
                "bytes": len(anchor_bytes),
                "sha256": anchor_digest,
            },
            "made_stdout_sha256": hashlib.sha256(raw_stdout.encode("utf-8")).hexdigest(),
            "made_handback_sha256": hashlib.sha256(raw_handback.encode("utf-8")).hexdigest(),
            "handback": handback,
            "target_verification": {
                "target_path": handback["target_path"],
                "exists": target_exists,
                "bytes": len(target_bytes),
                "actual_sha256": target_digest,
                "reported_sha256": handback.get("resulting_digest"),
                "exact_expected_content": target_bytes == TARGET_TEXT,
                "passed": verification_passed,
            },
            "typed_verification": _verification_result_json(
                pass_result if pass_result is not None else failure_result
            ),
            "lease_usage_before": before["lease"],
            "lease_usage_after": after["lease"],
            "lease_accrual": asdict(accrued),
            "lease_release": asdict(released),
            "registry_before": before,
            "registry_after": after,
            "final_state": after["work_item"]["state"],
            "provider_base_url": dispatch["provider_base_url"],
            "timeout_ms": dispatch["timeout_ms"],
        }
        writeback["branch"] = _git_value("branch", "--show-current")
        writeback["head"] = _git_value("rev-parse", "HEAD")
        _write_json(artifacts_dir / "writeback.json", writeback)
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "made_result_written_back_and_lease_closed",
            "at": received_at.isoformat(),
            "lease_id": active.lease_id,
            "final_state": after["work_item"]["state"],
            "outcome": released.outcome,
            "used_calls": released.used_calls,
            "used_ms": released.used_ms,
        })
        return writeback
    finally:
        conn.close()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run the scoped Control Plane lease phase")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument(
        "--artifacts-dir", type=Path, default=Path("experiment-artifacts/final-lease-lifecycle")
    )
    prepare_parser.add_argument("--provider-workspace-root", required=True)
    prepare_parser.add_argument("--workspace-access-root", type=Path, required=True)
    prepare_parser.add_argument("--target-path", required=True)
    followup_parser = subparsers.add_parser("prepare-followup")
    followup_parser.add_argument("--artifacts-dir", type=Path, required=True)
    followup_parser.add_argument("--database-path", type=Path, required=True)
    followup_parser.add_argument("--provider-workspace-root", required=True)
    followup_parser.add_argument("--workspace-access-root", type=Path, required=True)
    followup_parser.add_argument("--target-path", required=True)
    complete_parser = subparsers.add_parser("complete")
    complete_parser.add_argument(
        "--artifacts-dir", type=Path, default=Path("experiment-artifacts/final-lease-lifecycle")
    )
    complete_parser.add_argument("--database-path", type=Path)
    complete_parser.add_argument("--made-stdout", type=Path, required=True)
    complete_parser.add_argument("--handback", type=Path, required=True)
    complete_parser.add_argument("--workspace-access-root", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        result = prepare(
            args.artifacts_dir,
            provider_workspace_root=args.provider_workspace_root,
            workspace_access_root=args.workspace_access_root,
            target_path=args.target_path,
        )
    elif args.command == "prepare-followup":
        result = prepare_followup(
            args.artifacts_dir,
            args.database_path,
            provider_workspace_root=args.provider_workspace_root,
            workspace_access_root=args.workspace_access_root,
            target_path=args.target_path,
        )
    else:
        result = complete(
            args.artifacts_dir,
            args.made_stdout,
            args.handback,
            workspace_access_root=args.workspace_access_root,
            database_path=args.database_path,
        )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
