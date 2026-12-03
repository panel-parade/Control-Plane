"""Minimum viable verification adapter (ADR-006 §6).

Runs the command a work item declares, captures the exit code, the SHA-256 of
stdout and stderr, and the SHA-256 of each named artefact, then feeds those as
typed evidence records into the existing verification path (verification.checks
+ verification.transition). Evidence-free completion claims are still rejected
EVIDENCE_MISSING by the state machine; nothing here bypasses that gate.
"""

from __future__ import annotations

import hashlib
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Sequence

from .checks import Check, verify
from .evidence import EvidenceRecord, EvidenceType, VerificationResult
from .transition import can_claim_complete
from .validation import InvalidEvidenceError

DEFAULT_TIMEOUT_S = 300


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


@dataclass(frozen=True)
class Artefact:
    path: str
    sha256: str


@dataclass(frozen=True)
class ExecutionResult:
    execution_id: str
    command: str
    exit_code: int
    stdout_sha256: str
    stderr_sha256: str
    artefacts: tuple[Artefact, ...]
    duration_ms: int

    @property
    def outcome(self) -> str:
        return f"exit-{self.exit_code}"

    @property
    def output_bytes(self) -> int:
        return 64 + 64 + sum(len(a.path) + 64 for a in self.artefacts)


def run_command(
    execution_id: str,
    command: str,
    *,
    cwd: Optional[Path] = None,
    artefacts: Sequence[str] = (),
    timeout_s: int = DEFAULT_TIMEOUT_S,
) -> ExecutionResult:
    """Execute the declared local command and hash everything it produced."""
    if not execution_id or not execution_id.strip():
        raise ValueError("execution_id is required")
    if not command or not command.strip():
        raise ValueError("command is required")
    started = time.perf_counter()
    completed = subprocess.run(
        command, shell=True, cwd=str(cwd) if cwd else None,
        capture_output=True, timeout=timeout_s,
    )
    duration_ms = int((time.perf_counter() - started) * 1000)
    base = Path(cwd) if cwd else Path.cwd()
    hashed = tuple(
        Artefact(path, sha256_file((base / path).resolve())) for path in artefacts
    )
    return ExecutionResult(
        execution_id=execution_id,
        command=command,
        exit_code=completed.returncode,
        stdout_sha256=sha256_bytes(completed.stdout),
        stderr_sha256=sha256_bytes(completed.stderr),
        artefacts=hashed,
        duration_ms=duration_ms,
    )


def evidence_records(
    work_id: str,
    result: ExecutionResult,
    attached_by: str,
    attached_ts: Optional[datetime] = None,
) -> tuple[EvidenceRecord, ...]:
    """Typed evidence records for one execution: the tool execution plus each artefact."""
    now = attached_ts or datetime.now(timezone.utc)
    records = [EvidenceRecord(
        evidence_id=result.execution_id, work_id=work_id,
        type=EvidenceType.TOOL_EXECUTION, reference=result.execution_id,
        attached_by=attached_by, attached_ts=now)]
    records += [EvidenceRecord(
        evidence_id=f"artefact-{artefact.sha256[:16]}", work_id=work_id,
        type=EvidenceType.ARTIFACT,
        reference=f"{artefact.path}@sha256:{artefact.sha256}",
        attached_by=attached_by, attached_ts=now) for artefact in result.artefacts]
    return tuple(records)


class LocalExecutionSource:
    """ExternalSource implementation over the executions this adapter actually ran."""

    def __init__(self, results: Sequence[ExecutionResult] = ()) -> None:
        self._results = {result.execution_id: result for result in results}
        self._artefacts = {
            (artefact.path, artefact.sha256)
            for result in results for artefact in result.artefacts
        }

    def commit_exists(self, repo: str, sha: str) -> bool:
        return False

    def test_result_passing(self, run_id: str) -> bool:
        return False

    def artifact_exists(self, uri: str, digest: str) -> bool:
        return (uri, digest) in self._artefacts

    def document_revision_exists(self, doc: str, revision: str) -> bool:
        return False

    def tool_execution_outcome(self, execution_id: str) -> Optional[str]:
        result = self._results.get(execution_id)
        return result.outcome if result is not None else None


def verify_execution(
    work_id: str,
    result: ExecutionResult,
    expected: str,
    checked_ts: datetime,
    artefact_paths: Sequence[str] = (),
) -> VerificationResult:
    """Run the existing verification process over the adapter's evidence."""
    records = evidence_records(work_id, result, "verification-adapter")
    if not can_claim_complete(work_id, records):
        raise InvalidEvidenceError("the adapter produced no structurally valid evidence")
    checks = [Check(result.execution_id, expected_outcome=expected)]
    checks += [Check(f"artefact-{artefact.sha256[:16]}")
               for artefact in result.artefacts if artefact.path in artefact_paths]
    return verify(
        work_id,
        records,
        checks,
        LocalExecutionSource([result]),
        checked_ts,
    )
