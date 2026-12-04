"""Run A - the baseline arm of the spike (ADR-006 §1.6).

The same seeded workload as the spike arm, but with no briefs, no leases, no pre-investigation
gate and no cross-project query: every increment is re-supplied the whole project register dump.

No model is invoked here, so every token figure is a byte-derived estimate recorded as
``token_measure = "estimated"`` and ``model_calls`` is the declared one-call-per-increment
baseline, not a provider report. The measurable quantity is what the re-supply costs.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path
from typing import Optional

if __package__ in (None, ""):  # direct execution: python implementation/metrics/run_a.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from metrics.harness import Increment, MetricsHarness, estimate_tokens  # noqa: E402
from schema.db import initialize, open_programme_db, programme_db_path  # noqa: E402
from spike.load_seed import SEED_PATH, load  # noqa: E402

RUN_ID = "run-a"
ARM = "baseline"
PROVIDER = "baseline-no-model"
MODEL_CALLS_PER_INCREMENT = 1


def context_dump(conn: sqlite3.Connection, project_id: str) -> str:
    """Everything a worker is re-supplied in the baseline arm: the whole project register."""
    tables = {
        "work_items": "SELECT * FROM work_items WHERE project_id = ? ORDER BY created_ts, work_id",
        "audit_log": """SELECT a.* FROM audit_log a JOIN work_items w ON w.work_id = a.work_id
                        WHERE w.project_id = ? ORDER BY a.audit_id""",
        "evidence_refs": "SELECT * FROM evidence_refs WHERE project_id = ? ORDER BY work_id, seq",
        "observations": """SELECT * FROM observations WHERE project_id = ?
                           ORDER BY recorded_ts, observation_id""",
    }
    payload = {name: [dict(r) for r in conn.execute(sql, (project_id,)).fetchall()]
               for name, sql in tables.items()}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def record_increment(
    harness: MetricsHarness,
    conn: sqlite3.Connection,
    work_id: str,
    project_id: str,
    work_type: Optional[str],
) -> Increment:
    started = time.perf_counter()
    dump = context_dump(conn, project_id)
    assembly_ms = round((time.perf_counter() - started) * 1000)
    investigation = work_type == "investigation"
    return harness.record(
        project_id=project_id,
        work_id=work_id,
        provider_id=PROVIDER,
        model_calls=MODEL_CALLS_PER_INCREMENT,
        tokens_in=estimate_tokens(dump),
        tokens_out=0,
        token_measure="estimated",
        wall_clock_ms=assembly_ms,
        brief_bytes=0,
        reattach_bytes=len(dump.encode("utf-8")),
        investigations_attempted=1 if investigation else 0,
        investigations_blocked=0,
        lease_used=0,
        accepted=1,
        rejected=0,
        rejection_code=None,
    )


def run(
    db_path: Optional[str] = None,
    out_path: Optional[Path] = None,
    seed_path: Optional[Path] = None,
    fresh: bool = True,
) -> dict:
    """Seed the workload, replay it without the spike apparatus, and aggregate the metrics."""
    resolved = programme_db_path(db_path)
    if fresh and resolved.exists():
        resolved.unlink()
    conn = open_programme_db(str(resolved))
    try:
        seed = seed_path.read_text(encoding="utf-8") if seed_path else None
        world = load(conn, seed=json.loads(seed) if seed else None)
        harness = MetricsHarness(conn, RUN_ID, ARM)
        items = {item.work_id: item for item in world.register.query()}
        for work_id in world.work_ids:
            item = items[work_id]
            record_increment(harness, conn, work_id, item.project_id, item.work_type)
        projects = [p.project_id for p in world.projects.list()]
        report = {
            "run_id": RUN_ID,
            "arm": ARM,
            "db_path": str(resolved),
            "work_items": len(world.work_ids),
            "projects": projects,
            "increments": len(harness.increments()),
            "programme": harness.aggregate(),
            "per_project": {p: harness.aggregate(p) for p in projects},
        }
        if out_path:
            report["jsonl"] = str(out_path)
            report["records_written"] = harness.write_jsonl(out_path)
        return report
    finally:
        conn.close()


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run A baseline of the spike workload")
    parser.add_argument("--db", help="on-disk programme database path (never :memory:)")
    parser.add_argument("--out", help="write the increment rows to this JSONL file")
    parser.add_argument("--seed", help=f"alternative seed file (default {SEED_PATH.name})")
    parser.add_argument("--keep", action="store_true",
                        help="reuse an existing database instead of starting clean")
    args = parser.parse_args(argv)
    report = run(
        db_path=args.db,
        out_path=Path(args.out) if args.out else None,
        seed_path=Path(args.seed) if args.seed else None,
        fresh=not args.keep,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    programme = report["programme"]
    print(
        f"Run A: {report['increments']} increments, "
        f"{programme['reattach_bytes']} reattach bytes, "
        f"{programme['brief_bytes']} brief bytes, "
        f"investigations {programme['investigations_attempted']} attempted / "
        f"{programme['investigations_blocked']} blocked"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
