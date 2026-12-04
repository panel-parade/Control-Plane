# Control Plane authorised transaction — blocked

## Outcome

The fresh CP registry contains a leasable item, but CP cannot produce the required
evidence-backed brief for that same item through the current supported registration
and state-transition paths. No lease was granted, no MADE handoff was produced, and
no provider work was requested.

## Provisioning declaration

The registry state was provisioned by Control Plane's registration path for this
transaction. `schema.db.open_programme_db` initialized a new on-disk database from
`implementation/schema/schema.sql`; `services.projects.ProjectRegistry.register`
registered project `made-runtime`; and `services.register.Register.create` registered
work item `made-runtime-cp-authorized-doc-path`. The database is
`C:\Users\wildo\.copilot\repos\copilot-worktrees\Control-Plane\panel-parade-super-barnacle\state\control-plane-authorised-transaction.db`.
That path did not exist before this run. No prior experiment database or seed fixture
was reused.

## Registered state and brief diagnostic

- Project: `made-runtime`, repository `panel-parade/MADE-runtime`, status `active`.
- Work item: `made-runtime-cp-authorized-doc-path`, state `Assigned`, type `Execution`,
  work type `document`, reasoning class `large`, estimated cost `600000` ms.
- Target: `README_runtime.md`. The done criterion includes a concrete Python verification
  command and expected exit code; the exact registered criterion is in
  `registry-snapshot.json`.
- `ReasoningLeases.candidates()` returned this item as its sole candidate. The CP
  compiler produced a diagnostic `cp-brief-v1` of 1,449 canonical bytes,
  SHA-256/bundle ID
  `761abaa0a1bc6cab7747f24ab2565c5f8faee677d23494502a9e566a05bcc533`.
- That brief has `evidence_bundle: []` and `evidence_gap: true`; it is not a valid
  MADE handoff. `brief-candidate.json` preserves the exact compiler output. No lease
  ID, grant timestamp, or deadline exists.

The intended evidence is grounded in the existing MADE file
`runtime/coding_provider_v1.py` (workspace-relative lines 100–109), which validates
that coding paths remain relative to the provider workspace. Its SHA-256 at inspection
was `6a1958027cee02877425a0d3c3c4e689d38c22c5c493aa0c99dd843e9cb452d1`.

## Blocking invariant

`Register.create` creates an `Assigned` item and its `CREATE` audit row, but does not
register evidence refs. The only existing CP path that attaches `evidence_refs` is
`StateMachine._attach_evidence`, called for T4 (`Active` → `Claimed Complete`) and
T7 (`Assigned` → `Claimed Complete`). T1 (`Assigned` → `Active`) does not attach
evidence. Lease candidates are restricted to `Assigned` and `Active`; there is no
transition from `Claimed Complete` back to either eligible state. A verification
failure also leaves the item `Claimed Complete`.

Consequently, a legitimate non-empty evidence bundle can only be obtained after the
item leaves the lease-eligible states. Adding refs directly to SQLite or claiming the
work complete before MADE performs it would bypass CP's supported path or misstate
completion, so neither was done. The combined CP grant plus evidence-backed brief
cannot be produced under the current invariant. No source, schema, test, ADR, or MADE
workspace files were changed.

## Provenance

Control Plane branch: `panel-parade-final-lease-lifecycle-phase`

HEAD at provisioning: `84531a7511a8ed9ab4ef08dcfe07931a52cd2446`
