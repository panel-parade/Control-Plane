"""Programme-wide cross-project query (ADR-006 §1.5): a SEEK finding is visible to SAGE.

Relevance is exact-match only. A finding recorded by another project is visible to a project
when it was recorded against one of that project's work items, or when its reference is one of
that project's recorded evidence ids. No search, ranking or inference.
"""
from __future__ import annotations

import pytest

SEEK_ITEM = "seek-observation-duplicate-check"
SAGE_ITEM = "sage-reinvestigation-limit"


def test_a_seek_finding_is_visible_when_sage_queries(world):
    rows = world.observations.cross_project("sage")

    assert [(o.project_id, o.kind) for o in rows] == [("seek", "stale_reference")]
    finding = rows[0]
    assert finding.work_id is None
    assert finding.reference in world.evidence("sage-lease-grant-order")
    assert finding.status == "open"


def test_an_unlinked_finding_is_not_visible(world):
    # SEEK's duplicate check is about a SEEK item and cites nothing SAGE holds.
    assert any(o.kind == "duplicate_detected" for o in world.observations.query("seek"))
    assert all(o.kind != "duplicate_detected" for o in world.observations.cross_project("sage"))
    assert world.observations.cross_project("seek") == ()


def test_a_finding_recorded_by_sage_on_a_seek_item_is_visible_to_seek(world):
    recorded = world.observations.record(
        "sage", "missing_artefact",
        "SAGE looked for the artefact SEEK's verification item names and found none",
        "sage-worker", work_id="seek-cross-project-observations",
    )

    rows = world.observations.cross_project("seek")
    assert [(o.observation_id, o.project_id, o.work_id) for o in rows] == [
        (recorded.observation_id, "sage", "seek-cross-project-observations")]
    # SAGE's own view is unchanged: it sees SEEK's seeded finding, not its own record.
    assert [(o.project_id, o.kind) for o in world.observations.cross_project("sage")] == [
        ("seek", "stale_reference")]


def test_resolved_findings_can_be_excluded(world):
    target = world.observation_id("seek", "stale_reference")
    world.observations.resolve(target, "programme-manager", "manager")

    open_findings = world.observations.cross_project("sage", status="open")
    assert all(o.observation_id != target for o in open_findings)
    assert any(o.observation_id == target and o.status == "resolved"
               for o in world.observations.cross_project("sage"))


def test_an_unrelated_project_is_not_leaked(world):
    world.projects.register("third", "architecture/ADR-005-Derived-Status.md", "panel-parade/third")
    world.register.create(
        "third-unrelated", "third", "Something else entirely", "spike-loader",
        assigned_to="other", item_type="Execution", work_type="document",
    )
    world.observations.record("third", "stale_reference", "unrelated to either project", "other",
                              work_id="third-unrelated")

    assert all(o.project_id != "third" for o in world.observations.cross_project("sage"))
    assert all(o.project_id != "third" for o in world.observations.cross_project("seek"))


def test_the_query_rejects_an_unknown_status(world):
    with pytest.raises(ValueError, match="unknown observation status"):
        world.observations.cross_project("sage", status="pending")
