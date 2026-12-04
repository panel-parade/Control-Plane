"""Project Brief compiler (ADR-006 §1.4): the attachment unit for the coding slot.

A brief is a pure function of register state. It reads the Work Register, the
Observation Registry, the derived exception ledger and the lease table only -
never a transcript, never a chat summary, never a search index. Nothing is
inferred: fields with no registered value are ``null`` or empty.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from exceptions import ExceptionStatus
from services.leases import DEFAULT_LEASE_CALLS
from services.observations import ObservationRegistry
from services.programme import ProgrammeState, utc

BRIEF_SCHEMA = "cp-brief-v1"
BRIEF_CHAR_CAP = 8192
VERIFICATION_REQUIRED_TYPES = ("code", "investigation")

# Canonical done_criterion clause (ADR-006 §4): <outcome> | verify: <cmd> | expect: <expected>
_VERIFY_CLAUSE = re.compile(
    r"\|\s*verify:\s*(?P<command>.+?)\s*\|\s*expect:\s*(?P<expected>.+?)\s*$", re.S)
# Evidence locator: <path>[#L<start>-L<end>][@sha256:<digest>]
_LOCATOR = re.compile(
    r"^(?P<path>[^#@\s]+)"
    r"(?:#L(?P<start>\d+)-L(?P<end>\d+))?"
    r"(?:@sha256:(?P<digest>[0-9a-f]{64}))?$")
_OPEN_ITEM_STATES = ("Assigned", "Active", "Blocked", "Claimed Complete")
_NEXT_ACTION = {
    "Assigned": "activate the item under a reasoning lease",
    "Active": "implement, then attach evidence and claim complete",
    "Blocked": "resolve the recorded block before any implementation",
    "Claimed Complete": "run the declared verification command and attach its evidence",
    "Complete": "none",
    "Archived": "none",
}


class BriefError(ValueError):
    code = "BRIEF_INVALID"


class OverScoped(BriefError):
    """The brief exceeds the hard cap; the work item must be split, never truncated."""

    code = "OVER_SCOPED"


class VerificationCommandMissing(BriefError):
    code = "VERIFICATION_COMMAND_MISSING"


@dataclass(frozen=True)
class Brief:
    bundle_id: str
    canonical: str
    payload: dict

    @property
    def char_count(self) -> int:
        return len(self.canonical)

    @property
    def byte_count(self) -> int:
        return len(self.canonical.encode("utf-8"))


def canonicalise(payload: dict) -> str:
    """Key-sorted, compact, ASCII-escaped JSON with CRLF line endings."""
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return text.replace("\r\n", "\n").replace("\n", "\r\n")


class BriefCompiler:
    def __init__(
        self,
        conn: sqlite3.Connection,
        programme: Optional[ProgrammeState] = None,
        *,
        default_model_calls: int = DEFAULT_LEASE_CALLS,
    ) -> None:
        self._conn = conn
        self._programme = programme or ProgrammeState(conn)
        self._observations = ObservationRegistry(conn)
        self._default_model_calls = default_model_calls

    def compile(self, project_id: str, work_id: str, as_of: Optional[object] = None) -> Brief:
        item = self._conn.execute(
            "SELECT * FROM work_items WHERE work_id = ?", (work_id,)).fetchone()
        if item is None:
            raise BriefError(f"work item not found: {work_id}")
        if item["project_id"] != project_id:
            raise BriefError(f"{work_id} is not a work item of project {project_id}")

        verification = self._verification(item)
        generated_at = utc(as_of) if as_of is not None else utc(item["last_update_ts"])
        ledger = self._programme.ledger(generated_at)
        status = self._programme.project_status(project_id, generated_at, ledger).status

        payload = {
            "schema": BRIEF_SCHEMA,
            "project_id": project_id,
            "work_id": work_id,
            "generated_at": generated_at.isoformat(),
            "intent": f"{project_id}/{work_id}: {item['done_criterion']}",
            "derived_status": str(status),
            "done_criterion": item["done_criterion"],
            "open_exceptions": self._open_exceptions(ledger, project_id, generated_at),
            "relevant_observations": self._relevant_observations(work_id, project_id),
            "evidence_gap": self._evidence_refs(work_id) == [],
            "pending_decisions": self._pending_decisions(project_id),
            "evidence_bundle": self._evidence_bundle(work_id),
            "verification": verification,
            "budget": self._budget(item, work_id, generated_at),
            "next_action": self._next_action(item),
        }

        canonical = canonicalise(payload)
        if len(canonical) > BRIEF_CHAR_CAP:
            raise OverScoped(
                f"brief for {work_id} is {len(canonical)} characters, cap is {BRIEF_CHAR_CAP}; "
                "split the work item")
        return Brief(hashlib.sha256(canonical.encode("utf-8")).hexdigest(), canonical, payload)

    def _verification(self, item: sqlite3.Row) -> dict:
        match = _VERIFY_CLAUSE.search(item["done_criterion"])
        if match is None:
            if item["work_type"] in VERIFICATION_REQUIRED_TYPES:
                raise VerificationCommandMissing(
                    f"{item['work_id']} is {item['work_type']} work with no 'verify:' clause "
                    "in its done_criterion (ADR-006 §4)")
            return {"command": None, "expected": None}
        return {"command": match.group("command"), "expected": match.group("expected")}

    def _open_exceptions(self, ledger, project_id, as_of: datetime) -> list[dict]:
        return [
            {
                "kind": record.type.value,
                "age_min": int((as_of - record.detected_ts).total_seconds() // 60),
            }
            for record in ledger
            if record.project_id == project_id and record.status is ExceptionStatus.OPEN
        ]

    def _relevant_observations(self, work_id: str, project_id: str) -> list[dict]:
        own = list(self._observations.for_work_item(work_id))
        evidence_ids = {row["evidence_id"] for row in self._evidence_refs(work_id)}
        foreign = [o for o in self._observations.cross_project(project_id)
                   if o.reference in evidence_ids]
        seen, result = set(), []
        for observation in sorted(own + foreign, key=lambda o: (o.recorded_ts, o.observation_id)):
            if observation.observation_id in seen:
                continue
            seen.add(observation.observation_id)
            result.append({
                "observation_id": observation.observation_id,
                "kind": observation.kind,
                "summary": observation.detail,
                "status": observation.status,
            })
        return result

    def _evidence_refs(self, work_id: str) -> list[sqlite3.Row]:
        return self._conn.execute(
            """SELECT er.*, a.event_type FROM evidence_refs er
               JOIN audit_log a ON a.audit_id = er.audit_id
               WHERE er.work_id = ? ORDER BY er.seq""",
            (work_id,),
        ).fetchall()

    def _evidence_bundle(self, work_id: str) -> list[dict]:
        entries = []
        for row in self._evidence_refs(work_id):
            match = _LOCATOR.match(row["evidence_id"])
            if match is None:
                raise BriefError(
                    f"evidence id is not a valid locator: {row['evidence_id']!r} on {work_id}")
            entries.append({
                "path": match.group("path"),
                "line_start": int(match.group("start")) if match.group("start") else None,
                "line_end": int(match.group("end")) if match.group("end") else None,
                "why": f"{row['event_type']} attached {row['evidence_id']} at seq {row['seq']}",
            })
        return entries

    def _pending_decisions(self, project_id: str) -> list[str]:
        placeholders = ", ".join("?" * len(_OPEN_ITEM_STATES))
        rows = self._conn.execute(
            f"""SELECT work_id FROM work_items
                WHERE project_id = ? AND item_type = 'Decision'
                  AND state IN ({placeholders}) ORDER BY work_id""",
            (project_id, *_OPEN_ITEM_STATES),
        ).fetchall()
        return [row["work_id"] for row in rows]

    def _budget(self, item: sqlite3.Row, work_id: str, as_of: datetime) -> dict:
        lease = self._conn.execute(
            """SELECT * FROM reasoning_leases
               WHERE work_id = ? AND released_at IS NULL
               ORDER BY granted_at DESC LIMIT 1""",
            (work_id,),
        ).fetchone()
        if lease is not None:
            return {
                "max_model_calls": lease["budget_calls"],
                "max_wall_clock_ms": max(
                    int((utc(lease["deadline"]) - utc(lease["granted_at"])).total_seconds() * 1000),
                    0),
            }
        return {"max_model_calls": self._default_model_calls,
                "max_wall_clock_ms": item["estimated_cost_ms"]}

    def _next_action(self, item: sqlite3.Row) -> str:
        action = _NEXT_ACTION[item["state"]]
        if item["state"] == "Blocked" and item["block_reason"]:
            action = f"{action}: {item['block_reason']}"
        return action
