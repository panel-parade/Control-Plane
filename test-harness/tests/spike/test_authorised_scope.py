from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from briefs.compiler import BriefCompiler
from services.leases import ReasoningLeases
from services.projects import ProjectRegistry
from services.programme import ProgrammeState
from services.register import Register
from services.state_machine import Actor, StateMachine
from spike.final_phase import (
    _canonical_workspace_root,
    _declared_target_paths,
    build_made_input,
    made_input_digest,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def _dispatch_fixture(conn, workspace_root, criterion, *, attach_evidence=True):
    workspace = Path(workspace_root)
    workspace.mkdir(parents=True, exist_ok=True)
    evidence_path = workspace / "README.md"
    evidence_path.write_bytes(b"Scope test workspace evidence.\n")
    projects = ProjectRegistry(conn)
    projects.register("scope-project", "intent://scope-test", workspace_root, created_at=NOW.isoformat())
    projects.attest("scope-project", at=NOW.isoformat())
    register = Register(conn)
    register.create(
        "scope-work",
        "scope-project",
        criterion,
        "test",
        assigned_to="test",
        item_type="Execution",
        work_type="document",
        reasoning_class="large",
        estimated_cost_ms=1_000,
    )
    if attach_evidence:
        evidence_id = (
            "README.md#L1-L1@sha256:"
            + hashlib.sha256(evidence_path.read_bytes()).hexdigest()
        )
        assert StateMachine(conn).transition(
            "scope-work", "Active", Actor("test", "worker"), [evidence_id]
        ).accepted
    programme = ProgrammeState(conn)
    leases = ReasoningLeases(conn, projects, programme)
    lease = leases.grant(provider_id="test-provider", as_of=NOW)
    brief = BriefCompiler(conn, programme).compile("scope-project", "scope-work", as_of=NOW)
    return lease, brief


def test_made_input_contains_separate_canonical_scope_and_digest(conn, tmp_path):
    criterion = (
        "Create only `docs/controlled.txt` and `README.md` | "
        "verify: python -c \"assert True\" | expect: exit-0"
    )
    lease, brief = _dispatch_fixture(conn, str(tmp_path / "provider-workspace"), criterion)

    payload = build_made_input(conn, lease, brief)

    assert set(payload) == {"lease", "brief", "authorised_scope"}
    assert payload["authorised_scope"] == {
        "workspace_root": str(tmp_path / "provider-workspace"),
        "target_paths": ["README.md", "docs/controlled.txt"],
    }
    assert "authorised_scope" not in brief.payload
    assert "authorised_scope" not in payload["brief"]["canonical"]
    assert brief.payload["evidence_gap"] is False
    assert brief.payload["evidence_bundle"]
    assert made_input_digest(payload) != made_input_digest({
        **payload,
        "authorised_scope": {
            "workspace_root": payload["authorised_scope"]["workspace_root"],
            "target_paths": ["docs/another.txt"],
        },
    })


@pytest.mark.parametrize("repo_path", ["relative/workspace", "../workspace", ""])
def test_scope_refuses_non_absolute_workspace_roots(repo_path):
    with pytest.raises(ValueError, match="absolute"):
        _canonical_workspace_root(repo_path)


def test_scope_canonicalises_absolute_provider_paths():
    assert _canonical_workspace_root("/srv//provider/workspace") == "/srv/provider/workspace"
    assert _canonical_workspace_root("C:/provider//workspace") == "C:\\provider\\workspace"


@pytest.mark.parametrize(
    "criterion",
    [
        "Work has no target | verify: true | expect: exit-0",
        "Create only `../outside.txt` | verify: true | expect: exit-0",
        "Create only `/absolute/file.txt` | verify: true | expect: exit-0",
    ],
)
def test_scope_refuses_missing_or_escaping_declared_targets(criterion):
    with pytest.raises(ValueError, match="target"):
        _declared_target_paths(criterion)


def test_made_input_requires_the_exact_active_cp_lease(conn, tmp_path):
    lease, brief = _dispatch_fixture(
        conn,
        str(tmp_path / "provider-workspace"),
        "Create only `docs/controlled.txt` | verify: true | expect: exit-0",
    )
    released = ReasoningLeases(
        conn, ProjectRegistry(conn), ProgrammeState(conn)
    ).release(lease.lease_id, "blocked", as_of=NOW)

    with pytest.raises(ValueError, match="exact active Control Plane lease"):
        build_made_input(conn, released, brief)


def test_made_input_rejects_brief_without_persisted_evidence(conn, tmp_path):
    lease, brief = _dispatch_fixture(
        conn,
        str(tmp_path / "provider-workspace"),
        "Create only `docs/controlled.txt` | verify: true | expect: exit-0",
        attach_evidence=False,
    )

    with pytest.raises(ValueError, match="non-empty evidence bundle"):
        build_made_input(conn, lease, brief)
