# ADR-006 One Slot, Two Projects — Spike Contract v1

Status: Accepted — FROZEN (§1 contract text is v1 and is not edited)
Version: Spike Contract v1 (2026-12-03); v1.1 sign-off of the flagged gaps recorded in §10
Decision owner: Intent Owner ("My decision is - GO")
Scope: experiment, not product development. Nothing in this ADR authorises new subsystems.

Question under test: can a Control Plane state architecture plus project briefs, observation
memory, reasoning leases and a single coding slot support multiple concurrent projects while
reducing repeated reasoning, repeated investigation, context reconstruction and Intent Owner
involvement?

Out of scope by decision: planners, DCRR, optimisation engines, agent swarms, governance layers,
embeddings, cloud orchestration. If a contract item is impossible as written it is reported as a
blocker (see §7), not replaced.

## 1. Contract (frozen)

Identifiers: `project_id` is a stable human-meaningful slug (e.g. `seek`, `sage`). Every register
record carries it. `bundle_id` is the SHA-256 of the canonical brief payload (CRLF-normalised,
key-sorted JSON).

### 1.1 Project Registry (new, in the global programme database)

```sql
CREATE TABLE projects(project_id TEXT PRIMARY KEY, intent_ref TEXT NOT NULL,
    repo_path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','parked','complete','archived')),
    created_at TEXT NOT NULL, last_attested_at TEXT,
    reasoning_budget_calls INTEGER NOT NULL DEFAULT 0, reasoning_budget_ms INTEGER NOT NULL DEFAULT 0);
```

`project_id` is added as a NOT NULL column to `work_items`, `observations` and `evidence_refs`.
Existing DB guards (`register_guard`, `work_items_state_guard`, `work_items_no_delete`,
observations open→resolved-only) remain intact and keep working.

### 1.2 Work Register additions (three columns on `work_items`)

`work_type IN ('code','document','verification','investigation','decision')`;
`reasoning_class IN ('deterministic','small','large')`;
`estimated_cost_ms INTEGER NOT NULL DEFAULT 0`.
Only `reasoning_class='large'` is eligible for the coding slot.

### 1.3 Lease table

```sql
CREATE TABLE reasoning_leases(lease_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
    work_id TEXT NOT NULL, provider_id TEXT NOT NULL,
    budget_calls INTEGER NOT NULL, budget_ms INTEGER NOT NULL,
    used_calls INTEGER NOT NULL DEFAULT 0, used_ms INTEGER NOT NULL DEFAULT 0,
    granted_at TEXT NOT NULL, deadline TEXT NOT NULL, released_at TEXT,
    outcome TEXT CHECK (outcome IN ('completed','parked','over_budget','expired')));
```

Invariant: at most one row with `released_at IS NULL`. Enforced in code AND with a SQLite trigger.
Grant order is deterministic: derived status RED, then AMBER, then GREEN; within a class the oldest
outstanding `work_id`. No scoring model. Over-budget projects are parked with a `progress_gap`
exception.

### 1.4 Project Brief (the attachment unit)

Deterministic, byte-reproducible JSON produced only by Control Plane, hard cap 8192 characters. If
a brief would exceed the cap the work item is over-scoped and must be split, never truncated.

Fields: `schema` (`cp-brief-v1`), `project_id`, `work_id`, `generated_at`, `intent` (one sentence),
`derived_status`, `done_criterion` (verbatim from register), `open_exceptions [{kind, age_min}]`,
`relevant_observations [{observation_id, kind, summary, status}]` (must include cross-project
observations), `evidence_gap`, `pending_decisions []`, `evidence_bundle [{path, line_start,
line_end, why}]`, `verification {command, expected}`, `budget {max_model_calls,
max_wall_clock_ms}`, `next_action`.

Rules: no transcript text, no chat summaries, no narrative filler. `evidence_bundle` is asserted
relevance from the register — no ranking, no search, no inference. `verification.command` is
mandatory for `code` and `investigation` work.

### 1.5 Observation Registry and Pre-Investigation Check

`specifications/Observation-Registry-Spec.md` as drafted (append-only, 12-kind vocabulary,
governance kinds reserved to the Intent Owner). The gate runs before ANY investigation is claimed,
evaluated in order:

1. an open observation of the same kind for the same (`project_id`, `work_id`) exists → REFUSE
   `duplicate_open_observation` plus the observation id;
2. no new evidence since the last observation on that item → REFUSE `no_new_evidence`;
3. the recorded trigger no longer holds → REFUSE `trigger_invalid`;
4. the item already has 2 investigations → REFUSE `reinvestigation_limit` and raise an exception
   for Intent Owner attention.

Every refusal writes an observation recording the refusal and its reason. Refusals are the primary
success signal. A programme-wide cross-project query makes a finding recorded for SEEK visible to
SAGE.

### 1.6 Metrics (instrumented from the first run)

Per increment: `model_calls`, `tokens_in`, `tokens_out`, `wall_clock_ms`, `brief_bytes`,
`investigations_attempted`, `investigations_blocked`, `lease_used`, accepted/rejected with
rejection code, and reattach bytes re-supplied. Aggregated per project and programme-wide.

## 2. Realisation in this repository

| Contract item | Where it lives |
|---|---|
| ADR | this file (`architecture/`, as instructed; ADR-001…005 remain in `decisions/`) |
| Schema | `implementation/schema/schema.sql` + migrations in `implementation/schema/db.py` |
| Project Registry | `implementation/services/projects.py` |
| Programme read model (snapshot → exceptions → derived status) | `implementation/services/programme.py` |
| Reasoning leases | `implementation/services/leases.py` |
| Pre-Investigation Check | `implementation/services/investigation.py` |
| Cross-project query | `ObservationRegistry.cross_project()` in `implementation/services/observations.py` |
| Brief compiler | `implementation/briefs/compiler.py` |
| Verification adapter | `implementation/verification/adapter.py` |
| Metrics harness + Run A | `implementation/metrics/harness.py`, `implementation/metrics/run_a.py` |
| Spike programme (SEEK/SAGE work items) | `implementation/spike/seed.json`, `implementation/spike/load_seed.py` |
| Brief fixtures | `test-harness/fixtures/briefs/*.json` |

Imports follow the existing convention: `implementation/` is on `sys.path` (see
`test-harness/pytest.ini`), so `services.*`, `briefs.*`, `metrics.*`, `spike.*` are absolute.

## 3. Determinism rules adopted by the compiler

- **Canonical payload**: `json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`,
  then CRLF-normalisation of the document (`\r\n` for every line break; JSON already escapes newlines
  inside strings). `bundle_id = sha256(canonical.encode("utf-8")).hexdigest()`.
- **generated_at** is register-derived, not wall-clock: it is the item's `last_update_ts` unless the
  caller supplies an evaluation time. A brief is a pure function of register state, which is what
  makes byte-reproducibility testable. All derived fields (exception ages, status) use the same
  evaluation time.
- **derived_status** is the project's derived status from `status/derive.py` (GREEN/AMBER/RED/COMPLETE);
  leases classify items by their project's status.
- **intent** is composed only from register fields — `"<project_id>/<work_id>: <done_criterion>"` —
  because the frozen schema stores no separate intent text. `done_criterion` is also carried verbatim
  so the composition is auditable.
- **evidence_bundle** entries come only from `evidence_refs` rows. A registered evidence id asserts a
  line range with the locator form `<path>#L<start>-L<end>@sha256:<digest>`; when the register asserts
  no range, `line_start`/`line_end` are `null` rather than invented. `why` is factual register metadata
  (evidence type plus the audit event that attached it), never prose.
- **relevant_observations** are exact joins on recorded values: observations whose `work_id` equals the
  briefed item (any project), plus observations recorded by another project whose `reference` is exactly
  equal to one of the item's own `evidence_refs`. No search, ranking or inference.
- **pending_decisions** are the project's open `item_type='Decision'` work items (state not
  Complete/Archived), listed by `work_id`.
- **budget**: `max_wall_clock_ms` is the lease deadline minus `granted_at` when a lease is active,
  otherwise `estimated_cost_ms`; `max_model_calls` is the lease `budget_calls` or the project's
  per-lease default.
- **Cap**: if the canonical payload exceeds 8192 characters the compiler raises `OVER_SCOPED`; the
  item must be split.

## 4. Verification declaration (flagged contract gap)

The contract requires `verification.command` per work item but the frozen schema adds no field for it
and `Work-Register-Spec` §8 / `Evidence-Spec` §9.1 leave machine-readable criteria open. Rather than
invent a new table, the spike records the declaration in the register's existing mandatory text field
using a canonical clause:

```
<observable outcome> | verify: <local command> | expect: <expected>
```

`briefs/compiler.py` parses `verify:` / `expect:` from `done_criterion`. For `work_type` `code` or
`investigation` a missing `verify:` clause raises `VERIFICATION_COMMAND_MISSING` (the contract's
"mandatory"). `done_criterion` in the brief is still the verbatim register string. This is a
sourcing decision forced by the frozen schema, not a new mechanism.

Signed off in Contract v1.1 (§10) as **the spike's only spec-boundary crossing**: approved for the
spike only, with `VERIFICATION_COMMAND_MISSING` as the fail-closed path. No schema columns are added
for it and the clause must not be extended beyond the spike. It is reserved for Intent Owner review
after the experiment.

## 5. Re-investigation records and metrics tables (flagged additions)

- `Observation-Registry-Spec` §8 counts "re-investigation records" but defines no storage. The spike
  realises them as an append-only `investigations` table (one row per granted claim: id, project_id,
  work_id, kind, trigger_ref, claimed_by, claimed_ts). Refusals are observations, per contract §1.5.
- Trigger validity (§1.5 rule 3) uses a cited live record: `trigger_ref` must be an open observation id
  or an open exception id in the derived ledger at gate time. Otherwise `trigger_invalid`. This keeps
  the vocabulary finite without inventing a trigger language (`Observation-Registry-Spec` §11.6 stays open).
- `increment_metrics` stores the §1.6 metric set. It is the metrics harness's storage, not a new
  register.
- `investigation_limit` defaults to 2 and is overridden per project in code (mirrors
  `exceptions/thresholds.py` overrides); `projects` DDL is frozen so no config column was added.
- Control Plane's current architecture has no durable home for an exception the Intent Owner raises:
  the derived ledger is recomputed on every read, so a raised `progress_gap` (the
  `reinvestigation_limit` and `over_budget` park exceptions the contract requires) vanishes at the next
  derivation. The spike stores those raises in an append-only `escalations` table (`escalation_id`,
  project_id, work_id, exception_type, raised_ts, reason, status open/closed, closed_ts, closed_by) and
  `ProgrammeState.ledger()` replays open rows as detections alongside the derived ones. It is a
  durability record for raises, not a second exception engine.

## 6. Programme database path

`schema.db.open_programme_db()` returns the on-disk programme SQLite file: `--db` / `CONTROL_PLANE_DB`
/ default `state/control-plane.db` (git-ignored). It refuses `:memory:` and empty paths. Existing
`connect(":memory:")` is unchanged so the pre-existing suite keeps running as before.

## 7. Blockers and open gaps carried forward

Contract v1.1 (§10) adjudicates items 1-6 below; items 7-10 remain open observations rather than
signed-off decisions.

1. `verification.command` has no home in the frozen schema (§4 workaround flagged).
2. `evidence_refs` stores `evidence_id` only, so `line_start`/`line_end` exist only when the registered
   id asserts them; the schema was not extended to add them.
3. Token counts in Run A are byte-derived estimates (`bytes/4`), flagged as `estimated`; no model is
   invoked in the baseline arm, so Run A's model/token figures are not model-reported. Approved in v1.1
   with a binding condition: every affected row keeps `token_measure='estimated'`, and those rows are
   excluded from any claim of a 50 % or greater reduction.
4. `projects.intent_ref` is a reference, not prose, hence the composed `intent` sentence in §3.
5. `Observation-Registry-Spec` §11.6 (trigger vocabulary) remains open; §5 is the spike's minimal answer.
6. The SEEK and SAGE repositories are not present in this workspace. Every seed and fixture evidence
   locator therefore cites Control-Plane files, and cross-project brief relevance only ever matches when
   two projects assert the *same* evidence locator. This is accepted in v1.1 as a **limitation of the
   evidence, not a passed result**: what the spike demonstrates is `cross_project()` behaviour
   (programme-wide visibility of a finding recorded by another project). Cross-project *relevance*
   inside a brief is not demonstrated by these fixtures and stays unproven until real SEEK/SAGE
   evidence is registered.
7. A lease is a one-shot allowance: over-budget releases close it (`outcome='over_budget'`) and the
   project is parked; there is no resumable or re-granted lease, and project budget counters are
   charged at accrual time rather than at release.
8. `load_seed` waits `SEED_PHASE_GAP_S` (5 ms) between the observation phase and the transition phase.
   Without it, evidence and observation timestamps tie at microsecond resolution and gate rule 2
   ("no new evidence") becomes order-dependent. Any future real-data load must guarantee strictly
   ordered timestamps or compare evidence with an explicit tolerance.
9. The single-active-lease rule is enforced by BEFORE triggers, which fire before `CHECK` and foreign
   key enforcement; a raw insert that violates both reports the lease message. `CHECK`/FK behaviour is
   asserted with the slot released (`test_spike_schema_guards.py`).
10. Run A is the baseline arm only. No spike-arm run of the same workload exists yet, so the delta is
    not yet measured; Run A's figures are the reference point for Run B.

## 8. Run A baseline (runnable, measured)

```
python implementation/metrics/run_a.py --db state/run-a.db --out state/run-a.jsonl [--seed <path>] [--keep]
```

Run against `implementation/spike/seed.json` on 2026-12-03: 5 increments over 2 projects (SEEK 2, SAGE 3),
5 model calls, 17,608 bytes of register re-supplied per programme (`tokens_in` estimate 4,400),
0 brief bytes, 0 lease usage, 2 investigations attempted, 0 blocked, 0 refusals, 5 accepted claims.
Compiling briefs for the same 5 items yields 6,024 characters in total (largest 1,670, cap 8,192), i.e.
the same context re-attachment would cost 34 % of the baseline if every item were briefed. That is a
static comparison of re-attached bytes on the baseline workload, not a measured Run B delta, and not a
model-token measurement, so the §10 item 6 exclusion does not apply to it. It is not evidence of a
reduction in Intent Owner involvement or repeated reasoning; the experiment's question is still open.

## 9. Deliberately not built

No planner, no DCRR, no optimisation or scoring model, no scheduler, no embeddings or retrieval, no
agent swarm, no governance layer, no cloud orchestration, no UI, no background workers, no Run B arm
(Run A baseline only), and no change to the State Machine T1-T7 or to any existing DB guard.

## 10. Contract v1.1 sign-off (2026-12-03)

Contract §1 (v1) is unchanged. The Intent-Owner-side adjudication of the flagged gaps is recorded here.

| # | Item | Disposition |
|---|---|---|
| 1 | `verification.command` carried as `<outcome> \| verify: <command> \| expect: <expected>` inside `done_criterion`, fail-closed via `VERIFICATION_COMMAND_MISSING` | **Approved for the spike only.** No schema columns. Must not be extended beyond the spike. Flagged in §4 as the spike's only spec-boundary crossing, for Intent Owner review after the experiment. |
| 2 | `line_start`/`line_end` null unless the registered locator asserts them | **Approved.** Null beats invented. Locator form `<path>#L<start>-L<end>@sha256:<digest>` retained. |
| 3 | `intent` composed from register fields | **Approved**, on condition that `done_criterion` stays verbatim. |
| 4 | Gate rule 3 minimal trigger vocabulary | **Approved.** No trigger language invented; `Observation-Registry-Spec` §11.6 stays open. |
| 5 | `investigations` and `escalations` tables | **Approved as required additions.** The ledger-recomputation point is recorded in §5 as a finding about Control Plane's current architecture, not as an implementation detail. |
| 6 | Byte-derived token estimates | **Approved.** `token_measure='estimated'` on every affected row; those rows are excluded from any ≥50 % claim. |
| 7 | Line budget (1,780 non-test Python lines + 201 DDL against a ~900 target) | **Flagged, accepted, closed.** Completeness over golfing; no trimming. |
| 8 | Fixtures and seed citing Control-Plane files because SEEK/SAGE repos are absent | **Accepted as a limitation of the evidence, not a passed result** (§7 item 6). Only `cross_project()` behaviour was demonstrated; cross-project relevance is unproven. |

No further scope for the Control Plane half. Run B requires MADE's execution half and is not started
from this repository on its own.

## Version history

| Version | Date | Change |
|---|---|---|
| v1 | 2026-12-03 | Spike Contract v1 frozen and committed; realisation and flagged gaps recorded. |
| v2 | 2026-12-03 | Implementation landed and validated (923 tests). Records the `escalations` durability table, Run A command and measured baseline figures, and gaps 6-10 (absent SEEK/SAGE repos, one-shot leases, seed timestamp gap, trigger ordering, no Run B yet). Contract §1 is unchanged. |
| v3 (Contract v1.1) | 2026-12-03 | Sign-off recorded in §10: gaps 1-6 approved (item 1 for the spike only and flagged as the sole spec-boundary crossing, item 6 with the estimated-token exclusion condition), the fixture/seed citation accepted as a limitation of the evidence, and the line-budget overrun accepted and closed. §4, §5 and §7 annotated to state each decision plainly. Contract §1 (v1) text is unchanged. |
