"""Run A - the baseline arm - and the metrics harness (ADR-006 §1.7).

Run A is the control: the same seeded workload, but with no briefs, no leases, no gate and no
cross-project query. Every number here is a byte-derived estimate (no model is invoked), which is
recorded as ``token_measure = "estimated"``. What Run A measures is the cost of re-supplying the
whole register every increment - the quantity the spike arm is meant to reduce.
"""

from __future__ import annotations

import json

import pytest

from metrics import run_a
from metrics.harness import AGGREGATED, Increment, MetricsHarness, estimate_tokens
from schema.db import open_programme_db
from services.projects import ProjectRegistry


METRIC_KEYS = {
    "run_id", "arm", "increment_id", "project_id", "work_id", "provider_id",
    "model_calls", "tokens_in", "tokens_out", "token_measure", "wall_clock_ms",
    "brief_bytes", "reattach_bytes", "investigations_attempted", "investigations_blocked",
    "lease_used", "accepted", "rejected", "rejection_code",
}


@pytest.fixture()
def report(tmp_path):
    return run_a.run(db_path=str(tmp_path / "run-a.db"), out_path=tmp_path / "run-a.jsonl")


def test_run_a_records_one_increment_per_work_item(report):
    assert report["run_id"] == "run-a"
    assert report["arm"] == "baseline"
    assert report["projects"] == ["sage", "seek"]
    assert report["work_items"] == 5
    assert report["increments"] == report["work_items"]
    assert report["records_written"] == report["increments"]


def test_the_baseline_uses_no_briefs_no_leases_and_no_gate(report):
    programme = report["programme"]
    assert programme["brief_bytes"] == 0
    assert programme["lease_used"] == 0
    assert programme["refusals"] == {}
    assert programme["rejected"] == 0
    assert programme["accepted"] == report["work_items"]
    # Only the two seeded investigation items would have attempted an investigation.
    assert programme["investigations_attempted"] == 2
    assert programme["investigations_blocked"] == 0
    assert programme["model_calls"] == report["work_items"]
    assert programme["tokens_in"] > 0


def test_baseline_reattaches_the_whole_register_every_increment(report, world):
    spike_bytes = sum(
        world.compiler.compile(project_id, work_id,
                               as_of="2026-01-06T10:00:00+00:00").char_count
        for project_id, work_id in (("seek", "seek-cross-project-observations"),
                                    ("sage", "sage-lease-grant-order"))
    )
    programme = report["programme"]
    # The baseline re-supplies the entire project register per increment; the spike arm's
    # comparable unit is one compiled brief. This is the measurable delta.
    assert spike_bytes > 1000
    assert programme["reattach_bytes"] > spike_bytes
    assert programme["reattach_bytes"] // report["increments"] > 1000


def test_increment_rows_are_persisted_and_written_as_jsonl(report, tmp_path):
    rows = [json.loads(line)
            for line in (tmp_path / "run-a.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == report["records_written"]
    assert all(METRIC_KEYS <= set(row) for row in rows)
    conn = open_programme_db(report["db_path"])
    try:
        stored = conn.execute(
            "SELECT * FROM increment_metrics WHERE run_id = 'run-a' ORDER BY increment_id"
        ).fetchall()
        assert [row["increment_id"] for row in stored] == [row["increment_id"] for row in rows]
        assert all(row["arm"] == "baseline" and row["brief_bytes"] == 0 for row in stored)
        # The baseline arm never touches the slot or the investigation register.
        assert conn.execute("SELECT COUNT(*) FROM reasoning_leases").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM investigations").fetchone()[0] == 0
    finally:
        conn.close()


def test_per_project_aggregates_sum_to_the_programme_total(report):
    per_project = report["per_project"]
    assert set(per_project) == {"sage", "seek"}
    for metric in AGGREGATED:
        assert sum(per_project[p][metric] for p in per_project) == report["programme"][metric]
    assert per_project["seek"]["increments"] == 2
    assert per_project["sage"]["increments"] == 3


def test_main_entry_point_runs_the_baseline(tmp_path, capsys):
    code = run_a.main(["--db", str(tmp_path / "cli.db"), "--out", str(tmp_path / "cli.jsonl")])
    assert code == 0
    assert "Run A:" in capsys.readouterr().out
    assert (tmp_path / "cli.db").exists() and (tmp_path / "cli.jsonl").exists()


def test_the_harness_rejects_unknown_metric_names(conn):
    harness = MetricsHarness(conn, "unit", "spike")
    with pytest.raises(ValueError, match="unknown metric"):
        harness.record(project_id="seek", work_id="x", provider_id="p", invented=1)
    with pytest.raises(ValueError, match="unknown metric"):
        harness.record(project_id="seek", work_id="x", provider_id="p", model_calls=1,
                       token_source="provider")
    with pytest.raises(ValueError, match="run_id and arm"):
        MetricsHarness(conn, "", "spike")


def test_refusals_are_counted_as_rejection_codes(conn):
    projects = ProjectRegistry(conn)
    projects.register("seek", "intent://seek", "/workspace/seek")
    projects.register("sage", "intent://sage", "/workspace/sage")
    harness = MetricsHarness(conn, "unit", "spike")
    for code in ("duplicate_open_observation", "duplicate_open_observation", "no_new_evidence"):
        harness.record(project_id="seek", work_id=None, provider_id="p", model_calls=0,
                       rejected=1, rejection_code=code)
    for _ in range(2):
        harness.record(project_id="sage", work_id=None, provider_id="p", model_calls=1,
                       accepted=1, rejection_code="trigger_invalid")
    aggregate = harness.aggregate()
    assert aggregate["refusals"] == {"duplicate_open_observation": 2, "no_new_evidence": 1,
                                     "trigger_invalid": 2}
    assert aggregate["rejected"] == 3
    assert aggregate["increments"] == 5
    assert harness.aggregate("sage")["refusals"] == {"trigger_invalid": 2}


def test_estimate_tokens_and_increment_ids(conn):
    assert estimate_tokens("x" * 400) == 100
    ProjectRegistry(conn).register("seek", "intent://seek", "/workspace/seek")
    harness = MetricsHarness(conn, "unit", "spike")
    first = harness.record(project_id="seek", work_id=None, provider_id="p", model_calls=1)
    second = harness.record(project_id="seek", work_id=None, provider_id="p", model_calls=1)
    assert isinstance(first, Increment)
    assert first.increment_id != second.increment_id
    assert [row["increment_id"] for row in harness.increments()] == [
        first.increment_id, second.increment_id]
