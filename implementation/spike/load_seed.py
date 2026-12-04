"""Load the spike workload (ADR-006 §1.1) into a programme database.

Register records are created through the normal Register API, evidence is attached only
through legal State Machine transitions, and each evidence locator asserts real checked-in
lines with the SHA-256 of those lines computed at load time - nothing here is invented.

Order matters and is fixed: projects, work items, observations, then transitions, separated
by a short clock gap. Evidence attached by a transition is therefore strictly newer than any
observation recorded for that item.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from briefs.compiler import BriefCompiler
from services.investigation import InvestigationGate
from services.leases import ReasoningLeases
from services.observations import ObservationRegistry
from services.programme import ProgrammeState
from services.projects import ProjectRegistry
from services.register import Register
from services.state_machine import Actor, StateMachine
from verification.evidence import CheckFailure, VerificationResult, VerificationStatus

SEED_PATH = Path(__file__).with_name("seed.json")
REPO_ROOT = Path(__file__).resolve().parents[2]
LOAD_ACTOR = "spike-loader"
SEED_PHASE_GAP_S = 0.005


def read_lines(root: Path, path: str) -> list[str]:
    return (root / path).read_text(encoding="utf-8").splitlines()


def line_digest(root: Path, path: str, line_start: int, line_end: int) -> str:
    """SHA-256 of the asserted line range (1-based, inclusive, LF-normalised)."""
    lines = read_lines(root, path)
    if line_start < 1 or line_end > len(lines) or line_start > line_end:
        raise ValueError(f"{path}: no such line range {line_start}-{line_end} ({len(lines)} lines)")
    body = "\n".join(lines[line_start - 1:line_end]).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def locator_text(root: Path, entry: dict) -> str:
    start = entry.get("line_start")
    end = entry.get("line_end")
    span = f"#L{start}-L{end}" if start is not None and end is not None else ""
    if start is not None and end is None:
        raise ValueError(f"{entry.get('path')}: line_start without line_end")
    digest = line_digest(root, entry["path"], start, end) if start is not None else None
    return f"{entry['path']}{span}" + (f"@sha256:{digest}" if digest else "")


@dataclass
class SpikeWorld:
    """Every spike service wired to one connection, plus the seeded identifiers."""

    conn: sqlite3.Connection
    register: Register
    projects: ProjectRegistry
    observations: ObservationRegistry
    state_machine: StateMachine
    programme: ProgrammeState
    leases: ReasoningLeases
    gate: InvestigationGate
    compiler: BriefCompiler
    intent_owners: dict = field(default_factory=dict)
    work_ids: list = field(default_factory=list)
    locators: dict = field(default_factory=dict)
    observation_ids: dict = field(default_factory=dict)

    def observation_id(self, project_id: str, kind: str, work_id: Optional[str] = None) -> str:
        return self.observation_ids[f"{project_id}:{kind}:{work_id or '-'}"]

    def evidence(self, work_id: str) -> list[str]:
        return list(self.locators.get(work_id, []))


def load(
    conn: sqlite3.Connection,
    *,
    root: Path = REPO_ROOT,
    seed: Optional[dict] = None,
) -> SpikeWorld:
    seed = seed or json.loads(SEED_PATH.read_text(encoding="utf-8"))
    register = Register(conn)
    projects = ProjectRegistry(conn)
    state_machine = StateMachine(conn)

    intent_owners: dict[str, str] = {}
    for project in seed["projects"]:
        projects.register(project["project_id"], project["intent_ref"], project["repo_path"])
        intent_owners[project["project_id"]] = project.get("intent_owner", "intent-owner")

    work_ids: list[str] = []
    for item in seed["work_items"]:
        register.create(
            item["work_id"],
            item["project_id"],
            item["done_criterion"],
            LOAD_ACTOR,
            assigned_to=item.get("assigned_to"),
            required=bool(item.get("required", False)),
            item_type=item["item_type"],
            work_type=item.get("work_type"),
            reasoning_class=item.get("reasoning_class"),
            estimated_cost_ms=int(item.get("estimated_cost_ms", 0)),
        )
        work_ids.append(item["work_id"])

    planned: dict[str, list[str]] = {
        item["work_id"]: [locator_text(root, ref) for ref in (item.get("transitions") or [{}])[
            -1].get("evidence", [])]
        for item in seed["work_items"]
        if item.get("transitions")
    }

    observations = ObservationRegistry(conn, intent_owners)
    observation_ids: dict[str, str] = {}
    for obs in seed["observations"]:
        ref = obs.get("reference")
        source = obs.get("reference_from")
        if source:
            ref = planned[source["work_id"]][source["evidence_index"]]
        recorded = observations.record(
            obs["project_id"], obs["kind"], obs["detail"], obs["recorded_by"],
            work_id=obs.get("work_id"), reference=ref,
        )
        key = f"{obs['project_id']}:{obs['kind']}:{obs.get('work_id') or '-'}"
        observation_ids[key] = recorded.observation_id

    locators: dict[str, list[str]] = {}
    # Rule 2 of the Pre-Investigation Check compares the newest evidence on an item with
    # its newest observation. The evidence is attached by the transitions below, so the
    # phases are separated: whether a legitimate claim passes must not depend on how fast
    # this machine writes rows.
    time.sleep(SEED_PHASE_GAP_S)
    for item in seed["work_items"]:
        work_id = item["work_id"]
        owner = item.get("assigned_to")
        worker = Actor(owner, "worker")
        for step in item.get("transitions", []):
            declared = [locator_text(root, ref) for ref in step.get("evidence", [])]
            # T2-T3 use references as transition details; T1/T4/T7 attach them to the audit.
            refs = declared or [f"activity-reference:{work_id}:{step['to_state'].lower().replace(' ', '-')}"]
            result = state_machine.transition(work_id, step["to_state"], worker, refs)
            if not result.accepted:
                raise RuntimeError(
                    f"seed transition {work_id} -> {step['to_state']} rejected: "
                    f"{result.reason_code} {result.detail}")
            if step["to_state"] == "Claimed Complete":
                locators[work_id] = declared
        failure = item.get("verification_failure")
        if failure:
            refs = [locator_text(root, ref) for ref in failure.get("evidence", [])]
            verification = VerificationResult(
                VerificationStatus.FAIL,
                datetime.now(timezone.utc),
                (CheckFailure(refs[0] if refs else "", None, "SEEDED_VERIFICATION_FAILURE"),),
                tuple(refs),
            )
            result = state_machine.verification_failed(
                work_id, Actor(failure["actor"], "verifier"), refs,
                verification=verification)
            if not result.accepted:
                raise RuntimeError(
                    f"seed verification failure for {work_id} rejected: {result.reason_code}")
            locators.setdefault(work_id, []).extend(refs)

    programme = ProgrammeState(conn)
    return SpikeWorld(
        conn=conn,
        register=register,
        projects=projects,
        observations=observations,
        state_machine=state_machine,
        programme=programme,
        leases=ReasoningLeases(conn, projects, programme),
        gate=InvestigationGate(conn, observations, programme),
        compiler=BriefCompiler(conn, programme),
        intent_owners=intent_owners,
        work_ids=work_ids,
        locators=locators,
        observation_ids=observation_ids,
    )


def build(conn: sqlite3.Connection, *, root: Path = REPO_ROOT) -> SpikeWorld:
    """Load the seed and attest both projects so the programme read model is complete."""
    world = load(conn, root=root)
    for project_id in world.projects.list():
        world.projects.attest(project_id.project_id)
    return world
