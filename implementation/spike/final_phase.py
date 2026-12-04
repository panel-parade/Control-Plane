"""Test-only final lease lifecycle phase for the one-slot spike."""

from __future__ import annotations

import argparse
import hashlib
import json
import ntpath
import posixpath
import re
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from briefs.compiler import BriefCompiler  # noqa: E402
from metrics import run_a  # noqa: E402
from schema.db import open_programme_db  # noqa: E402
from services.leases import Lease, LeaseConflict, ReasoningLeases  # noqa: E402
from services.programme import ProgrammeState  # noqa: E402
from services.projects import ProjectRegistry  # noqa: E402
from services.register import Register  # noqa: E402
from spike.load_seed import build  # noqa: E402

PROVIDER_ID = "strata"
SYNTHETIC_PROJECT = "synthetic-third"
SYNTHETIC_WORK = "synthetic-third-slot-competition"
LEASE_BUDGET_CALLS = 6
LEASE_BUDGET_MS = 3_600_000
SEED_PROJECTS = ("sage", "seek")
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


def _git_value(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=Path(__file__).resolve().parents[2], text=True
    ).strip()


def prepare(artifacts_dir: Path, *, as_of: Optional[datetime] = None) -> dict:
    """Run A, create a CP lease and brief, then prove they survive a DB restart."""
    artifacts_dir = Path(artifacts_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    db_path = artifacts_dir / "lifecycle.db"
    if db_path.exists():
        raise FileExistsError(f"refusing to overwrite disposable database: {db_path}")

    baseline = run_a.run(
        db_path=str(artifacts_dir / "run-a.db"),
        out_path=artifacts_dir / "run-a.jsonl",
    )
    _write_json(artifacts_dir / "run-a-summary.json", baseline)

    now = as_of or datetime.now(timezone.utc)
    conn = open_programme_db(str(db_path))
    try:
        world = build(conn)
        world.projects.register(
            SYNTHETIC_PROJECT,
            "test-only synthetic contention project",
            "synthetic-third/disposable-test-project",
        )
        world.register.create(
            SYNTHETIC_WORK,
            SYNTHETIC_PROJECT,
            "Disposable third-project slot contender",
            "final-phase-test",
            assigned_to="final-phase-test",
            item_type="Execution",
            work_type="document",
            reasoning_class="large",
            estimated_cost_ms=LEASE_BUDGET_MS,
        )
        world.projects.attest(SYNTHETIC_PROJECT)

        candidates = [
            {"project_id": row["project_id"], "work_id": row["work_id"]}
            for row in world.leases.candidates(now)
        ]
        eligible_work = {(row["project_id"], row["work_id"]) for row in candidates}
        competing_projects = sorted({row["project_id"] for row in candidates})
        if not set(SEED_PROJECTS).intersection(competing_projects):
            raise AssertionError("no seeded project is eligible for the coding slot")
        if SYNTHETIC_PROJECT not in competing_projects:
            raise AssertionError("synthetic-third did not enter the lease candidate set")

        lease = world.leases.grant(
            provider_id=PROVIDER_ID,
            as_of=now,
            budget_calls=LEASE_BUDGET_CALLS,
            budget_ms=LEASE_BUDGET_MS,
        )
        if lease.project_id not in SEED_PROJECTS:
            raise AssertionError("the seeded candidate did not receive the first lease")
        try:
            world.leases.grant(provider_id=PROVIDER_ID, as_of=now)
        except LeaseConflict:
            second_grant_while_active = "LEASE_ACTIVE"
        else:
            raise AssertionError("a second project acquired the occupied single slot")
        brief = world.compiler.compile(lease.project_id, lease.work_id, as_of=now)
        request = {
            "lease": asdict(lease),
            "brief": {
                "bundle_id": brief.bundle_id,
                "byte_count": brief.byte_count,
                "canonical": brief.canonical,
            },
        }
        _write_json(artifacts_dir / "lease-request.json", request)
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "lease_granted",
            "at": now.isoformat(),
            "lease": asdict(lease),
            "competing_projects": competing_projects,
            "candidates": candidates,
            "second_grant_while_active": second_grant_while_active,
        })
    finally:
        conn.close()

    # Reopen the same on-disk database before MADE consumes the lease.
    restarted = open_programme_db(str(db_path))
    try:
        programme, leases = _new_services(restarted)
        resumed = leases.active()
        if resumed is None or asdict(resumed) != asdict(lease):
            raise AssertionError("the active CP lease did not survive the restart")
        resumed_brief = BriefCompiler(restarted, programme).compile(
            resumed.project_id, resumed.work_id, as_of=resumed.granted_at
        )
        if resumed_brief.bundle_id != brief.bundle_id:
            raise AssertionError("the CP brief changed across the restart")

        seeded_briefs = []
        register = Register(restarted)
        for item in register.query():
            if item.project_id not in SEED_PROJECTS:
                continue
            compiled = BriefCompiler(restarted, programme).compile(
                item.project_id, item.work_id, as_of=resumed.granted_at
            )
            seeded_briefs.append({
                "project_id": item.project_id,
                "work_id": item.work_id,
                "state": item.state,
                "reasoning_class": item.reasoning_class,
                "lease_eligible": (item.project_id, item.work_id) in eligible_work,
                "brief_bytes": compiled.byte_count,
                "bundle_id": compiled.bundle_id,
            })
        if len(seeded_briefs) != baseline["work_items"]:
            raise AssertionError("Run B did not compile the same seeded work items as Run A")
        _write_json(artifacts_dir / "run-b-brief-measurements.json", {
            "run_id": "run-b",
            "seeded_work_items": len(seeded_briefs),
            "token_measure": "unavailable",
            "token_measure_note": "MADE reports no token fields; no provider key is configured.",
            "per_item": seeded_briefs,
        })
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "restart_resumed_same_lease",
            "at": datetime.now(timezone.utc).isoformat(),
            "lease": asdict(resumed),
            "brief_bundle_id": resumed_brief.bundle_id,
        })
    finally:
        restarted.close()

    return {
        "db_path": str(db_path),
        "lease_request_path": str(artifacts_dir / "lease-request.json"),
        "lease_id": lease.lease_id,
        "brief_bundle_id": brief.bundle_id,
        "brief_bytes": brief.byte_count,
        "competing_projects": competing_projects,
        "restart_resumed_same_lease": True,
    }


def _lease_usage(stdout: dict) -> dict:
    if not isinstance(stdout, dict):
        raise ValueError("MADE JSON stdout must be an object")
    report = stdout.get("report", stdout)
    if not isinstance(report, dict) or "lease_usage" not in report:
        raise ValueError("MADE JSON stdout must contain report.lease_usage")
    receipt = report["lease_usage"]
    if not isinstance(receipt, dict) or set(receipt) != {"lease_id", "consumed", "usage"}:
        raise ValueError("MADE lease_usage must contain only lease_id, consumed and usage")
    usage = receipt["usage"]
    if not isinstance(usage, dict) or set(usage) != {"model_calls", "wall_clock_ms"}:
        raise ValueError("MADE usage must contain only model_calls and wall_clock_ms")
    for field in ("model_calls", "wall_clock_ms"):
        if type(usage[field]) is not int or usage[field] < 0:
            raise ValueError(f"MADE usage.{field} must be a non-negative integer")
    if receipt["consumed"] is not True:
        raise ValueError("MADE did not acknowledge consuming the CP lease")
    return receipt


def complete(artifacts_dir: Path, made_stdout_path: Path) -> dict:
    """Accrue MADE's receipt, release through CP, and verify the next contender."""
    artifacts_dir = Path(artifacts_dir)
    made_stdout_path = Path(made_stdout_path)
    db_path = artifacts_dir / "lifecycle.db"
    request_path = artifacts_dir / "lease-request.json"
    if not db_path.exists() or not request_path.exists():
        raise FileNotFoundError("prepare must create lifecycle.db and lease-request.json first")

    raw_stdout = made_stdout_path.read_text(encoding="utf-8")
    stdout = json.loads(raw_stdout)
    receipt = _lease_usage(stdout)
    (artifacts_dir / "made-stdout.json").write_text(
        raw_stdout, encoding="utf-8", newline="\n"
    )
    request = json.loads(request_path.read_text(encoding="utf-8"))
    expected_lease = request["lease"]
    if receipt["lease_id"] != expected_lease["lease_id"]:
        raise ValueError("MADE returned a different lease_id from the CP-granted lease")

    received_at = datetime.now(timezone.utc)
    conn = open_programme_db(str(db_path))
    try:
        programme, leases = _new_services(conn)
        register = Register(conn)
        active = leases.active()
        if active is None or asdict(active) != expected_lease:
            raise AssertionError("the persisted active lease differs from the CP request")
        if datetime.fromisoformat(active.deadline) <= received_at:
            raise RuntimeError("CP lease expired before MADE's receipt was applied")
        resumed_brief = BriefCompiler(conn, programme).compile(
            active.project_id, active.work_id, as_of=active.granted_at
        )
        if resumed_brief.bundle_id != request["brief"]["bundle_id"]:
            raise AssertionError("the CP brief did not resume unchanged in the completion process")
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "completion_process_resumed_same_lease_and_brief",
            "at": received_at.isoformat(),
            "lease_id": active.lease_id,
            "brief_bundle_id": resumed_brief.bundle_id,
        })

        try:
            leases.grant(provider_id=PROVIDER_ID, as_of=received_at)
        except LeaseConflict:
            active_contention = "LEASE_ACTIVE"
        else:
            raise AssertionError("a contender acquired the slot before the active lease released")

        usage = receipt["usage"]
        if usage["model_calls"] > active.budget_calls or usage["wall_clock_ms"] > active.budget_ms:
            raise ValueError("MADE usage exceeds the granted CP lease budget")
        accrued = leases.accrue(
            active.lease_id,
            calls=usage["model_calls"],
            ms=usage["wall_clock_ms"],
        )
        released = leases.release(active.lease_id, "completed", as_of=received_at)
        persisted_usage = leases.get(active.lease_id)
        if persisted_usage is None or (
            persisted_usage.used_calls != usage["model_calls"]
            or persisted_usage.used_ms != usage["wall_clock_ms"]
            or persisted_usage.outcome != "completed"
        ):
            raise AssertionError("CP did not persist MADE usage and completion outcome")
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "active_slot_rejected_competing_grant",
            "at": received_at.isoformat(),
            "competing_project": SYNTHETIC_PROJECT,
            "result": active_contention,
        })
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "made_usage_received_and_released",
            "at": received_at.isoformat(),
            "receipt": receipt,
            "accrued": asdict(accrued),
            "released": asdict(released),
        })

        next_lease = leases.grant(
            provider_id=PROVIDER_ID,
            as_of=received_at,
            budget_calls=LEASE_BUDGET_CALLS,
            budget_ms=LEASE_BUDGET_MS,
        )
        if next_lease.project_id == active.project_id:
            raise AssertionError("the next contender was not a different project")
        if next_lease.project_id != SYNTHETIC_PROJECT:
            raise AssertionError("synthetic-third did not acquire the released slot")
        if leases.active() is None or leases.active().lease_id != next_lease.lease_id:
            raise AssertionError("the next project's lease is not the sole active lease")
        second_released = leases.release(
            next_lease.lease_id, "completed", as_of=datetime.now(timezone.utc)
        )
        _append_event(artifacts_dir / "lifecycle.jsonl", {
            "event": "next_project_acquired_and_released",
            "at": second_released.released_at,
            "lease": asdict(second_released),
        })

        baseline = json.loads((artifacts_dir / "run-a-summary.json").read_text(
            encoding="utf-8"))
        seeded_briefs = json.loads(
            (artifacts_dir / "run-b-brief-measurements.json").read_text(encoding="utf-8")
        )["per_item"]
        run_b_per_project = {
            project_id: {
                "work_items": sum(row["project_id"] == project_id for row in seeded_briefs),
                "brief_bytes": sum(
                    row["brief_bytes"] for row in seeded_briefs
                    if row["project_id"] == project_id
                ),
            }
            for project_id in SEED_PROJECTS
        }
        for project_id, metrics in run_b_per_project.items():
            baseline_bytes = baseline["per_project"][project_id]["reattach_bytes"]
            metrics["run_a_reattach_bytes"] = baseline_bytes
            metrics["byte_reduction_percent"] = round(
                (baseline_bytes - metrics["brief_bytes"]) / baseline_bytes * 100
                if baseline_bytes else 0,
                2,
            )
        lease_eligibility = []
        for item in register.query():
            if item.project_id not in SEED_PROJECTS:
                continue
            if item.work_id == active.work_id:
                reason = "entered CP lease path"
            elif item.reasoning_class != "large":
                reason = "reasoning_class is not large"
            elif item.state not in ("Assigned", "Active"):
                reason = f"state {item.state!r} is not Assigned or Active"
            else:
                reason = "not in the single-slot candidate set"
            lease_eligibility.append({
                "project_id": item.project_id,
                "work_id": item.work_id,
                "state": item.state,
                "reasoning_class": item.reasoning_class,
                "eligible": item.work_id == active.work_id,
                "reason": reason,
            })
        run_a_reattach_bytes = baseline["programme"]["reattach_bytes"]
        run_b_brief_bytes = sum(row["brief_bytes"] for row in seeded_briefs)
        reduction_percent = (
            (run_a_reattach_bytes - run_b_brief_bytes) / run_a_reattach_bytes * 100
            if run_a_reattach_bytes else 0
        )
        result = {
            "run_id": "run-b",
            "arm": "briefs-with-test-only-lease",
            "seeded_work_items": len(seeded_briefs),
            "run_a_reattach_bytes": run_a_reattach_bytes,
            "run_b_brief_bytes": run_b_brief_bytes,
            "run_a_measurement_definition": (
                "Sum of UTF-8 bytes in the compact full project register dump reattached once "
                "for each of the five seeded increments."
            ),
            "run_b_measurement_definition": (
                "Sum of CP Brief.byte_count UTF-8 bytes for the same five seeded work items."
            ),
            "synthetic_third_in_byte_comparison": False,
            "byte_reduction_formula": (
                "(Run A reattach_bytes - Run B brief_bytes) / Run A reattach_bytes * 100"
            ),
            "byte_reduction_percent": round(reduction_percent, 2),
            "token_measure": "unavailable",
            "token_measure_note": (
                "Run A token_measure is estimated (byte-derived); MADE reports no token fields "
                "and no provider key is configured. No byte estimate is reported as model tokens."
            ),
            "made_usage": usage,
            "lease_id": active.lease_id,
            "lease_terms": {
                "project_id": active.project_id,
                "work_id": active.work_id,
                "provider_id": active.provider_id,
                "budget_calls": active.budget_calls,
                "budget_ms": active.budget_ms,
                "granted_at": active.granted_at,
                "deadline": active.deadline,
            },
            "restart_checkpoints": [
                "prepare closed and reopened lifecycle.db before MADE consumption",
                "complete process reopened the DB and recompiled the same brief before applying usage",
            ],
            "restart_resumed_same_lease_and_brief": True,
            "lease_usage_before": {
                "used_calls": active.used_calls,
                "used_ms": active.used_ms,
                "released_at": active.released_at,
                "outcome": active.outcome,
            },
            "lease_usage_after": {
                "used_calls": persisted_usage.used_calls,
                "used_ms": persisted_usage.used_ms,
                "released_at": persisted_usage.released_at,
                "outcome": persisted_usage.outcome,
            },
            "next_project_lease": asdict(second_released),
            "active_slot_contention": {
                "competing_project": SYNTHETIC_PROJECT,
                "result": active_contention,
            },
            "seeded_item_lease_eligibility": lease_eligibility,
            "run_a_per_project": {
                project: {
                    "work_items": baseline["per_project"][project]["increments"],
                    "reattach_bytes": baseline["per_project"][project]["reattach_bytes"],
                    "token_measure": "estimated",
                }
                for project in SEED_PROJECTS
            },
            "run_b_per_project": run_b_per_project,
            "run_a_token_measure_labels": sorted({
                row["token_measure"] for row in
                (json.loads(line) for line in
                 (artifacts_dir / "run-a.jsonl").read_text(encoding="utf-8").splitlines())
            }),
        }
        result["branch"] = _git_value("branch", "--show-current")
        result["head"] = _git_value("rev-parse", "HEAD")
        _write_json(artifacts_dir / "run-b.json", result)
        return result
    finally:
        conn.close()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run the final test-only lease phase")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument(
        "--artifacts-dir", type=Path, default=Path("experiment-artifacts/final-lease-lifecycle")
    )
    complete_parser = subparsers.add_parser("complete")
    complete_parser.add_argument(
        "--artifacts-dir", type=Path, default=Path("experiment-artifacts/final-lease-lifecycle")
    )
    complete_parser.add_argument("--made-stdout", type=Path, required=True)
    args = parser.parse_args(argv)
    result = prepare(args.artifacts_dir) if args.command == "prepare" else complete(
        args.artifacts_dir, args.made_stdout
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
