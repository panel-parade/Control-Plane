"""Test-only end-to-end lease lifecycle checks for the final spike phase."""

import json
from datetime import datetime, timezone

import pytest

from spike.final_phase import complete, prepare


def test_prepare_restarts_with_same_cp_lease_and_brief(tmp_path):
    artifacts = tmp_path / "artifacts"
    now = datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)

    result = prepare(artifacts, as_of=now)

    request = json.loads((artifacts / "lease-request.json").read_text(encoding="utf-8"))
    assert result["restart_resumed_same_lease"] is True
    assert result["lease_id"] == request["lease"]["lease_id"]
    assert request["lease"]["project_id"] == "seek"
    assert request["lease"]["work_id"] == "seek-observation-duplicate-check"
    assert request["lease"]["budget_ms"] == 3_600_000
    assert request["brief"]["bundle_id"] == result["brief_bundle_id"]
    assert result["competing_projects"] == ["seek", "synthetic-third"]
    events = [json.loads(line) for line in
              (artifacts / "lifecycle.jsonl").read_text(encoding="utf-8").splitlines()]
    assert events[0]["second_grant_while_active"] == "LEASE_ACTIVE"
    assert json.loads((artifacts / "run-a-summary.json").read_text(
        encoding="utf-8"))["work_items"] == 5


def test_complete_applies_made_usage_releases_and_allows_synthetic_contender(tmp_path):
    artifacts = tmp_path / "artifacts"
    now = datetime.now(timezone.utc)
    prepare(artifacts, as_of=now)
    receipt_path = artifacts / "receipt.json"
    receipt_path.write_text(json.dumps({
        "report": {
            "lease_usage": {
                "lease_id": "lease-seek-observation-duplicate-check-1",
                "consumed": True,
                "usage": {"model_calls": 2, "wall_clock_ms": 1500},
            }
        }
    }), encoding="utf-8")

    result = complete(artifacts, receipt_path)

    assert result["lease_usage_before"] == {
        "used_calls": 0, "used_ms": 0, "released_at": None, "outcome": None,
    }
    assert result["lease_usage_after"]["used_calls"] == 2
    assert result["lease_usage_after"]["used_ms"] == 1500
    assert result["lease_usage_after"]["outcome"] == "completed"
    assert result["next_project_lease"]["project_id"] == "synthetic-third"
    assert result["active_slot_contention"]["result"] == "LEASE_ACTIVE"
    assert result["run_b_per_project"]["seek"]["brief_bytes"] > 0
    assert result["run_b_per_project"]["sage"]["brief_bytes"] > 0
    assert result["run_a_reattach_bytes"] > result["run_b_brief_bytes"]
    assert result["run_a_token_measure_labels"] == ["estimated"]
    assert result["token_measure"] == "unavailable"


@pytest.mark.parametrize("receipt", [
    {"report": {"lease_usage": {
        "lease_id": "wrong-id", "consumed": True,
        "usage": {"model_calls": 1, "wall_clock_ms": 1},
    }}},
    {"report": {"lease_usage": {
        "lease_id": "lease-seek-observation-duplicate-check-1", "consumed": False,
        "usage": {"model_calls": 1, "wall_clock_ms": 1},
    }}},
    {"report": {"lease_usage": {
        "lease_id": "lease-seek-observation-duplicate-check-1", "consumed": True,
        "usage": {"model_calls": 1, "wall_clock_ms": 1, "tokens_in": 10},
    }}},
])
def test_complete_rejects_mismatched_or_unconfirmed_receipts(tmp_path, receipt):
    artifacts = tmp_path / "artifacts"
    prepare(artifacts)
    receipt_path = artifacts / "receipt.json"
    receipt_path.write_text(json.dumps(receipt), encoding="utf-8")

    with pytest.raises(ValueError):
        complete(artifacts, receipt_path)
