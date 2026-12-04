-- Control Plane v1: Work Register schema (SQLite).
-- Status is never stored on a work item (ADR-003).
-- One Slot, Two Projects spike: see ADR-006 (projects, work_type/reasoning_class/estimated_cost_ms,
-- evidence_refs.project_id, reasoning_leases, investigations, increment_metrics).

-- Project Registry (ADR-006 §1.1) lives in the same global programme database as the register.
CREATE TABLE IF NOT EXISTS projects (
    project_id             TEXT PRIMARY KEY NOT NULL CHECK (length(project_id) > 0),
    intent_ref             TEXT NOT NULL CHECK (length(trim(intent_ref)) > 0),
    repo_path              TEXT NOT NULL CHECK (length(trim(repo_path)) > 0),
    status                 TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active', 'parked', 'complete', 'archived')),
    created_at             TEXT NOT NULL,
    last_attested_at       TEXT,
    reasoning_budget_calls INTEGER NOT NULL DEFAULT 0 CHECK (reasoning_budget_calls >= 0),
    reasoning_budget_ms    INTEGER NOT NULL DEFAULT 0 CHECK (reasoning_budget_ms >= 0)
);

CREATE TRIGGER IF NOT EXISTS projects_no_delete
BEFORE DELETE ON projects
BEGIN
    SELECT RAISE(ABORT, 'projects cannot be deleted');
END;

CREATE TRIGGER IF NOT EXISTS projects_project_id_immutable
BEFORE UPDATE OF project_id ON projects
WHEN NEW.project_id IS NOT OLD.project_id
BEGIN
    SELECT RAISE(ABORT, 'project_id is immutable');
END;

CREATE TABLE IF NOT EXISTS work_items (
    work_id        TEXT PRIMARY KEY NOT NULL CHECK (length(work_id) > 0),
    project_id     TEXT NOT NULL CHECK (length(project_id) > 0),
    assigned_to    TEXT,
    state          TEXT NOT NULL CHECK (state IN (
                       'Assigned', 'Active', 'Blocked',
                       'Claimed Complete', 'Complete', 'Archived')),
    done_criterion TEXT NOT NULL CHECK (length(trim(done_criterion)) > 0),
    block_reason   TEXT,
    required       INTEGER NOT NULL DEFAULT 0 CHECK (required IN (0, 1)),
    created_ts     TEXT NOT NULL,
    last_update_ts TEXT NOT NULL,
    -- NULL only for legacy rows awaiting backfill; new rows must set it (services/item_types.py).
    item_type      TEXT CHECK (item_type IN (
                       'Decision', 'Validation', 'Execution', 'Observation', 'Exception')),
    -- ADR-006 §1.2. NULL until declared; only reasoning_class='large' may enter the coding slot.
    work_type      TEXT CHECK (work_type IN (
                       'code', 'document', 'verification', 'investigation', 'decision')),
    reasoning_class TEXT CHECK (reasoning_class IN ('deterministic', 'small', 'large')),
    estimated_cost_ms INTEGER NOT NULL DEFAULT 0 CHECK (estimated_cost_ms >= 0)
);

CREATE TRIGGER IF NOT EXISTS work_items_project_insert_guard
BEFORE INSERT ON work_items
WHEN NEW.project_id IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM projects WHERE project_id = NEW.project_id)
BEGIN
    SELECT RAISE(ABORT, 'work item project is not registered');
END;

CREATE TRIGGER IF NOT EXISTS work_items_project_update_guard
BEFORE UPDATE OF project_id ON work_items
WHEN NEW.project_id IS NOT OLD.project_id
BEGIN
    SELECT RAISE(ABORT, 'work item project ownership is immutable');
END;

-- A recorded item type cannot be changed.
CREATE TRIGGER IF NOT EXISTS work_items_item_type_guard
BEFORE UPDATE OF item_type ON work_items
WHEN OLD.item_type IS NOT NULL AND NEW.item_type IS NOT OLD.item_type
BEGIN
    SELECT RAISE(ABORT, 'item_type is immutable once recorded');
END;

CREATE INDEX IF NOT EXISTS idx_work_items_assigned_to ON work_items (assigned_to);
CREATE INDEX IF NOT EXISTS idx_work_items_state ON work_items (state);
CREATE INDEX IF NOT EXISTS idx_work_items_project_id ON work_items (project_id);
CREATE INDEX IF NOT EXISTS idx_work_items_last_update_ts ON work_items (last_update_ts);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id    TEXT NOT NULL REFERENCES work_items (work_id),
    event_type TEXT NOT NULL CHECK (event_type IN (
                   'CREATE', 'ASSIGNMENT', 'TRANSITION', 'VERIFICATION_FAILURE')),
    old_state  TEXT,
    new_state  TEXT NOT NULL,
    actor      TEXT NOT NULL CHECK (length(actor) > 0),
    timestamp  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_log_work_id ON audit_log (work_id);

-- Audit log is append-only.
CREATE TRIGGER IF NOT EXISTS audit_log_no_update
BEFORE UPDATE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_delete
BEFORE DELETE ON audit_log
BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;

-- evidence_ref is a list of evidence records per work item, in order of attachment.
-- Each record is linked to the audit entry that attached it and is append-only.
CREATE TABLE IF NOT EXISTS evidence_refs (
    work_id     TEXT NOT NULL REFERENCES work_items (work_id),
    project_id  TEXT NOT NULL CHECK (length(project_id) > 0),
    seq         INTEGER NOT NULL CHECK (seq >= 1),
    audit_id    INTEGER NOT NULL REFERENCES audit_log (audit_id),
    evidence_id TEXT NOT NULL CHECK (length(trim(evidence_id)) > 0),
    PRIMARY KEY (work_id, seq)
);

CREATE TRIGGER IF NOT EXISTS evidence_refs_no_update
BEFORE UPDATE ON evidence_refs
BEGIN
    SELECT RAISE(ABORT, 'evidence_refs is append-only');
END;

CREATE TRIGGER IF NOT EXISTS evidence_refs_no_delete
BEFORE DELETE ON evidence_refs
BEGIN
    SELECT RAISE(ABORT, 'evidence_refs is append-only');
END;

CREATE TRIGGER IF NOT EXISTS evidence_refs_ownership_guard
BEFORE INSERT ON evidence_refs
WHEN NEW.work_id IS NOT NULL AND NEW.project_id IS NOT NULL AND NEW.audit_id IS NOT NULL
     AND NOT EXISTS (
    SELECT 1
    FROM work_items w
    JOIN audit_log a ON a.audit_id = NEW.audit_id
    WHERE w.work_id = NEW.work_id
      AND w.project_id = NEW.project_id
      AND a.work_id = NEW.work_id
)
BEGIN
    SELECT RAISE(ABORT, 'evidence ownership must match its work item and audit');
END;

CREATE TABLE IF NOT EXISTS verification_results (
    audit_id             INTEGER PRIMARY KEY REFERENCES audit_log (audit_id),
    work_id              TEXT NOT NULL REFERENCES work_items (work_id),
    project_id           TEXT NOT NULL CHECK (length(project_id) > 0),
    status               TEXT NOT NULL CHECK (status IN ('pass', 'fail')),
    checked_ts           TEXT NOT NULL CHECK (length(trim(checked_ts)) > 0),
    checked_evidence_json TEXT NOT NULL,
    detail_json          TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS verification_results_insert_guard
BEFORE INSERT ON verification_results
WHEN NOT EXISTS (
    SELECT 1
    FROM work_items w
    JOIN audit_log a ON a.audit_id = NEW.audit_id
    WHERE w.work_id = NEW.work_id
      AND w.project_id = NEW.project_id
      AND a.work_id = NEW.work_id
      AND (
          (NEW.status = 'pass'
           AND a.event_type = 'TRANSITION'
           AND a.old_state = 'Claimed Complete'
           AND a.new_state = 'Complete')
          OR
          (NEW.status = 'fail'
           AND a.event_type = 'VERIFICATION_FAILURE'
           AND a.old_state = 'Claimed Complete'
           AND a.new_state = 'Claimed Complete')
      )
)
BEGIN
    SELECT RAISE(ABORT, 'verification result must match its work item and audit');
END;

CREATE TRIGGER IF NOT EXISTS verification_results_no_update
BEFORE UPDATE ON verification_results
BEGIN
    SELECT RAISE(ABORT, 'verification_results is append-only');
END;

CREATE TRIGGER IF NOT EXISTS verification_results_no_delete
BEFORE DELETE ON verification_results
BEGIN
    SELECT RAISE(ABORT, 'verification_results is append-only');
END;

-- Direct writes to state are prohibited: only the state machine may set it.
-- register_guard is retained for compatibility, but no longer authorizes state writes.
CREATE TABLE IF NOT EXISTS register_guard (
    id     INTEGER PRIMARY KEY CHECK (id = 1),
    allow_state_write INTEGER NOT NULL DEFAULT 0 CHECK (allow_state_write IN (0, 1))
);

INSERT OR IGNORE INTO register_guard (id, allow_state_write) VALUES (1, 0);

CREATE TRIGGER IF NOT EXISTS register_guard_insert_guard
BEFORE INSERT ON register_guard
WHEN NEW.allow_state_write != 0
BEGIN
    SELECT RAISE(ABORT, 'register_guard cannot authorize state writes');
END;

CREATE TRIGGER IF NOT EXISTS register_guard_update_guard
BEFORE UPDATE ON register_guard
WHEN NEW.id IS NOT OLD.id OR NEW.allow_state_write IS NOT OLD.allow_state_write
BEGIN
    SELECT RAISE(ABORT, 'register_guard is immutable');
END;

CREATE TRIGGER IF NOT EXISTS register_guard_no_delete
BEFORE DELETE ON register_guard
BEGIN
    SELECT RAISE(ABORT, 'register_guard cannot be deleted');
END;

DROP TRIGGER IF EXISTS work_items_state_guard;
CREATE TRIGGER work_items_state_guard
BEFORE UPDATE OF state ON work_items
WHEN NOT EXISTS (
    SELECT 1
    FROM audit_log a
    WHERE a.work_id = OLD.work_id
      AND a.audit_id = (
          SELECT MAX(latest.audit_id) FROM audit_log latest WHERE latest.work_id = OLD.work_id
      )
      AND a.event_type = 'TRANSITION'
      AND a.old_state IS OLD.state
      AND a.new_state IS NEW.state
      AND (
          NEW.state IS NOT 'Complete'
          OR EXISTS (
              SELECT 1 FROM verification_results v
              WHERE v.audit_id = a.audit_id
                AND v.work_id = OLD.work_id
                AND v.status = 'pass'
                AND v.checked_evidence_json != '[]'
          )
      )
)
BEGIN
    SELECT RAISE(ABORT, 'state change requires audit lineage and passing verification');
END;

-- Work items are never deleted (audit integrity).
CREATE TRIGGER IF NOT EXISTS work_items_no_delete
BEFORE DELETE ON work_items
BEGIN
    SELECT RAISE(ABORT, 'work items cannot be deleted');
END;

-- Observation Registry (Observation-Registry-Spec). Separate from the Work Register:
-- recording or resolving never changes work_items or audit_log.
CREATE TABLE IF NOT EXISTS observations (
    observation_id TEXT PRIMARY KEY NOT NULL CHECK (length(observation_id) > 0),
    project_id     TEXT NOT NULL CHECK (length(project_id) > 0),
    work_id        TEXT REFERENCES work_items (work_id),
    kind           TEXT NOT NULL CHECK (kind IN (
                       'missing_artefact', 'duplicate_detected', 'stale_reference',
                       'verification_issue', 'reproduction_issue', 'spec_gap',
                       'decision', 'validation', 'policy', 'authority',
                       'ratification', 'strategic_direction')),
    detail         TEXT NOT NULL CHECK (length(trim(detail)) > 0),
    reference      TEXT,
    recorded_by    TEXT NOT NULL CHECK (length(recorded_by) > 0),
    recorded_ts    TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
    resolved_by    TEXT,
    resolved_ts    TEXT,
    CHECK (
        (status = 'open' AND resolved_by IS NULL AND resolved_ts IS NULL)
        OR (status = 'resolved' AND resolved_by IS NOT NULL AND resolved_ts IS NOT NULL)
    )
);

CREATE TRIGGER IF NOT EXISTS observations_ownership_insert_guard
BEFORE INSERT ON observations
WHEN (NEW.project_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM projects p
    WHERE p.project_id = NEW.project_id
))
BEGIN
    SELECT RAISE(ABORT, 'observation project is not registered');
END;

CREATE TRIGGER IF NOT EXISTS observations_ownership_update_guard
BEFORE UPDATE OF project_id, work_id ON observations
WHEN NEW.project_id IS NOT OLD.project_id OR NEW.work_id IS NOT OLD.work_id
BEGIN
    SELECT RAISE(ABORT, 'observation ownership is immutable');
END;

CREATE INDEX IF NOT EXISTS idx_observations_work_id ON observations (work_id);
CREATE INDEX IF NOT EXISTS idx_observations_project_id ON observations (project_id);
CREATE INDEX IF NOT EXISTS idx_observations_kind ON observations (kind);
CREATE INDEX IF NOT EXISTS idx_observations_status ON observations (status);

-- Observations are never deleted.
CREATE TRIGGER IF NOT EXISTS observations_no_delete
BEFORE DELETE ON observations
BEGIN
    SELECT RAISE(ABORT, 'observations cannot be deleted');
END;

-- The only permitted update is open -> resolved, which may change only
-- status, resolved_by and resolved_ts. Everything else is immutable.
CREATE TRIGGER IF NOT EXISTS observations_update_guard
BEFORE UPDATE ON observations
WHEN NOT (
    OLD.status = 'open' AND NEW.status = 'resolved'
    AND NEW.observation_id IS OLD.observation_id
    AND NEW.project_id IS OLD.project_id
    AND NEW.work_id IS OLD.work_id
    AND NEW.kind IS OLD.kind
    AND NEW.detail IS OLD.detail
    AND NEW.reference IS OLD.reference
    AND NEW.recorded_by IS OLD.recorded_by
    AND NEW.recorded_ts IS OLD.recorded_ts
)
BEGIN
    SELECT RAISE(ABORT, 'observations are append-only; only open -> resolved is permitted');
END;

-- Reasoning Leases (ADR-006 §1.3). One coding slot: at most one active lease programme-wide,
-- enforced here and in services/leases.py.
CREATE TABLE IF NOT EXISTS reasoning_leases (
    lease_id     TEXT PRIMARY KEY NOT NULL CHECK (length(lease_id) > 0),
    project_id   TEXT NOT NULL CHECK (length(project_id) > 0),
    work_id      TEXT NOT NULL REFERENCES work_items (work_id),
    provider_id  TEXT NOT NULL CHECK (length(trim(provider_id)) > 0),
    budget_calls INTEGER NOT NULL CHECK (budget_calls >= 0),
    budget_ms    INTEGER NOT NULL CHECK (budget_ms >= 0),
    used_calls   INTEGER NOT NULL DEFAULT 0 CHECK (used_calls >= 0),
    used_ms      INTEGER NOT NULL DEFAULT 0 CHECK (used_ms >= 0),
    granted_at   TEXT NOT NULL,
    deadline     TEXT NOT NULL,
    released_at  TEXT,
    outcome      TEXT CHECK (outcome IN (
                       'completed', 'parked', 'over_budget', 'expired', 'blocked', 'failed'))
);

CREATE TRIGGER IF NOT EXISTS reasoning_leases_ownership_insert_guard
BEFORE INSERT ON reasoning_leases
WHEN NEW.project_id IS NOT NULL AND NEW.work_id IS NOT NULL
     AND NOT EXISTS (
    SELECT 1 FROM work_items w
    WHERE w.work_id = NEW.work_id AND w.project_id = NEW.project_id
)
BEGIN
    SELECT RAISE(ABORT, 'lease ownership must match its work item');
END;

CREATE TRIGGER IF NOT EXISTS reasoning_leases_ownership_update_guard
BEFORE UPDATE OF project_id, work_id ON reasoning_leases
WHEN NEW.project_id IS NOT NULL AND NEW.work_id IS NOT NULL
     AND NOT EXISTS (
    SELECT 1 FROM work_items w
    WHERE w.work_id = NEW.work_id AND w.project_id = NEW.project_id
)
BEGIN
    SELECT RAISE(ABORT, 'lease ownership must match its work item');
END;

CREATE INDEX IF NOT EXISTS idx_reasoning_leases_project ON reasoning_leases (project_id);
CREATE INDEX IF NOT EXISTS idx_reasoning_leases_work_id ON reasoning_leases (work_id);

CREATE TRIGGER IF NOT EXISTS reasoning_leases_single_active_insert
BEFORE INSERT ON reasoning_leases
WHEN NEW.released_at IS NULL
     AND EXISTS (SELECT 1 FROM reasoning_leases WHERE released_at IS NULL)
BEGIN
    SELECT RAISE(ABORT, 'one active reasoning lease at a time');
END;

CREATE TRIGGER IF NOT EXISTS reasoning_leases_single_active_update
BEFORE UPDATE OF released_at ON reasoning_leases
WHEN NEW.released_at IS NULL
     AND EXISTS (SELECT 1 FROM reasoning_leases WHERE released_at IS NULL
                 AND lease_id IS NOT NEW.lease_id)
BEGIN
    SELECT RAISE(ABORT, 'one active reasoning lease at a time');
END;

-- A lease accrues usage and is then released once; its terms are immutable.
CREATE TRIGGER IF NOT EXISTS reasoning_leases_update_guard
BEFORE UPDATE ON reasoning_leases
WHEN NOT (
    OLD.released_at IS NULL
    AND NEW.lease_id IS OLD.lease_id
    AND NEW.project_id IS OLD.project_id
    AND NEW.work_id IS OLD.work_id
    AND NEW.provider_id IS OLD.provider_id
    AND NEW.budget_calls IS OLD.budget_calls
    AND NEW.budget_ms IS OLD.budget_ms
    AND NEW.granted_at IS OLD.granted_at
    AND NEW.deadline IS OLD.deadline
    AND NEW.used_calls >= OLD.used_calls
    AND NEW.used_ms >= OLD.used_ms
)
BEGIN
    SELECT RAISE(ABORT, 'reasoning_leases: only usage accrual and release are permitted');
END;

CREATE TRIGGER IF NOT EXISTS reasoning_leases_no_delete
BEFORE DELETE ON reasoning_leases
BEGIN
    SELECT RAISE(ABORT, 'reasoning_leases cannot be deleted');
END;

-- Re-investigation records counted by the Pre-Investigation Check (ADR-006 §5;
-- Observation-Registry-Spec §8). Refusals are observations, not rows here.
CREATE TABLE IF NOT EXISTS investigations (
    investigation_id TEXT PRIMARY KEY NOT NULL CHECK (length(investigation_id) > 0),
    project_id       TEXT NOT NULL CHECK (length(project_id) > 0),
    work_id          TEXT NOT NULL REFERENCES work_items (work_id),
    kind             TEXT NOT NULL CHECK (kind IN (
                         'missing_artefact', 'duplicate_detected', 'stale_reference',
                         'verification_issue', 'reproduction_issue', 'spec_gap',
                         'decision', 'validation', 'policy', 'authority',
                         'ratification', 'strategic_direction')),
    trigger_ref      TEXT NOT NULL CHECK (length(trim(trigger_ref)) > 0),
    claimed_by       TEXT NOT NULL CHECK (length(claimed_by) > 0),
    claimed_ts       TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS investigations_ownership_insert_guard
BEFORE INSERT ON investigations
WHEN NEW.project_id IS NOT NULL AND NEW.work_id IS NOT NULL
     AND NOT EXISTS (
    SELECT 1 FROM work_items w
    WHERE w.work_id = NEW.work_id AND w.project_id = NEW.project_id
)
BEGIN
    SELECT RAISE(ABORT, 'investigation ownership must match its work item');
END;

CREATE INDEX IF NOT EXISTS idx_investigations_work_id ON investigations (work_id);
CREATE INDEX IF NOT EXISTS idx_investigations_project_id ON investigations (project_id);

CREATE TRIGGER IF NOT EXISTS investigations_no_update
BEFORE UPDATE ON investigations
BEGIN
    SELECT RAISE(ABORT, 'investigations is append-only');
END;

CREATE TRIGGER IF NOT EXISTS investigations_no_delete
BEFORE DELETE ON investigations
BEGIN
    SELECT RAISE(ABORT, 'investigations cannot be deleted');
END;

-- Metrics harness (ADR-006 §1.6). Append-only; aggregates are queried, never stored.
CREATE TABLE IF NOT EXISTS increment_metrics (
    increment_id             TEXT PRIMARY KEY NOT NULL CHECK (length(increment_id) > 0),
    run_id                   TEXT NOT NULL CHECK (length(run_id) > 0),
    arm                      TEXT NOT NULL CHECK (length(arm) > 0),
    project_id               TEXT,
    work_id                  TEXT,
    provider_id              TEXT,
    model_calls              INTEGER NOT NULL DEFAULT 0 CHECK (model_calls >= 0),
    tokens_in                INTEGER NOT NULL DEFAULT 0 CHECK (tokens_in >= 0),
    tokens_out               INTEGER NOT NULL DEFAULT 0 CHECK (tokens_out >= 0),
    token_measure            TEXT NOT NULL DEFAULT 'estimated'
                             CHECK (token_measure IN ('measured', 'estimated')),
    wall_clock_ms            INTEGER NOT NULL DEFAULT 0 CHECK (wall_clock_ms >= 0),
    brief_bytes              INTEGER NOT NULL DEFAULT 0 CHECK (brief_bytes >= 0),
    reattach_bytes           INTEGER NOT NULL DEFAULT 0 CHECK (reattach_bytes >= 0),
    investigations_attempted INTEGER NOT NULL DEFAULT 0 CHECK (investigations_attempted >= 0),
    investigations_blocked   INTEGER NOT NULL DEFAULT 0 CHECK (investigations_blocked >= 0),
    lease_used               INTEGER NOT NULL DEFAULT 0 CHECK (lease_used IN (0, 1)),
    accepted                 INTEGER NOT NULL DEFAULT 0 CHECK (accepted >= 0),
    rejected                 INTEGER NOT NULL DEFAULT 0 CHECK (rejected >= 0),
    rejection_code           TEXT,
    recorded_ts              TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS increment_metrics_ownership_insert_guard
BEFORE INSERT ON increment_metrics
WHEN (NEW.project_id IS NOT NULL AND NOT EXISTS (
         SELECT 1 FROM projects p WHERE p.project_id = NEW.project_id
     ))
  OR (NEW.work_id IS NOT NULL AND NOT EXISTS (
         SELECT 1 FROM work_items w
         WHERE w.work_id = NEW.work_id
           AND w.project_id = NEW.project_id
     ))
BEGIN
    SELECT RAISE(ABORT, 'metric ownership must match its project and work item');
END;

CREATE INDEX IF NOT EXISTS idx_increment_metrics_run ON increment_metrics (run_id, project_id);

CREATE TRIGGER IF NOT EXISTS increment_metrics_no_update
BEFORE UPDATE ON increment_metrics
BEGIN
    SELECT RAISE(ABORT, 'increment_metrics is append-only');
END;

CREATE TRIGGER IF NOT EXISTS increment_metrics_no_delete
BEFORE DELETE ON increment_metrics
BEGIN
    SELECT RAISE(ABORT, 'increment_metrics cannot be deleted');
END;

-- Exception escalations raised by the spike (over-budget parking, re-investigation limit).
-- The exception ledger is derived (ADR-003), so raised exceptions need a durable record;
-- ProgrammeState replays open escalations into the derived ledger. ADR-006 §5.
CREATE TABLE IF NOT EXISTS escalations (
    escalation_id TEXT PRIMARY KEY NOT NULL CHECK (length(escalation_id) > 0),
    project_id    TEXT NOT NULL CHECK (length(project_id) > 0),
    work_id       TEXT NOT NULL REFERENCES work_items (work_id),
    exception_type TEXT NOT NULL CHECK (exception_type IN
                    ('OWNERSHIP_GAP', 'PROGRESS_GAP', 'VERIFICATION_FAILURE', 'LONG_TERM_BLOCK')),
    detail        TEXT NOT NULL CHECK (length(trim(detail)) > 0),
    raised_by     TEXT NOT NULL CHECK (length(trim(raised_by)) > 0),
    raised_ts     TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed')),
    closed_ts     TEXT
);

CREATE TRIGGER IF NOT EXISTS escalations_ownership_insert_guard
BEFORE INSERT ON escalations
WHEN NEW.project_id IS NOT NULL AND NEW.work_id IS NOT NULL
     AND NOT EXISTS (
    SELECT 1 FROM work_items w
    WHERE w.work_id = NEW.work_id AND w.project_id = NEW.project_id
)
BEGIN
    SELECT RAISE(ABORT, 'escalation ownership must match its work item');
END;

CREATE INDEX IF NOT EXISTS idx_escalations_project ON escalations (project_id, status);

CREATE TRIGGER IF NOT EXISTS escalations_update_guard
BEFORE UPDATE ON escalations
WHEN NOT (
    OLD.status = 'open' AND NEW.status = 'closed' AND NEW.closed_ts IS NOT NULL
    AND NEW.escalation_id = OLD.escalation_id
    AND NEW.project_id = OLD.project_id
    AND NEW.work_id = OLD.work_id
    AND NEW.exception_type = OLD.exception_type
    AND NEW.detail = OLD.detail
    AND NEW.raised_by = OLD.raised_by
    AND NEW.raised_ts = OLD.raised_ts
)
BEGIN
    SELECT RAISE(ABORT, 'escalations: only open -> closed is permitted');
END;

CREATE TRIGGER IF NOT EXISTS escalations_no_delete
BEFORE DELETE ON escalations
BEGIN
    SELECT RAISE(ABORT, 'escalations cannot be deleted');
END;
