# Control Plane authorised transaction — blocked

> Historical snapshot: the opening outcome and registered-state sections record
> the initial diagnostic attempt only. Later transaction outcomes and locator
> remediation are recorded below and in `evidence-report.md`.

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

### Historical locator (superseded; do not reuse)

> The intended evidence is grounded in the existing MADE file
> `runtime/coding_provider_v1.py` (workspace-relative lines 100–109), which validates
> that coding paths remain relative to the provider workspace. Its SHA-256 at inspection
> was `6a1958027cee02877425a0d3c3c4e689d38c22c5c493aa0c99dd843e9cb452d1`.

This locator remains visible as historical provenance only. It points to an
obsolete revision and is not valid for current evidence.

## Blocking invariant (initial report; T1 evidence behavior later superseded)

The following describes the initial report state. T1 evidence persistence was
subsequently authorized and implemented in Control Plane; see the later
remediation record in `evidence-report.md`.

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

## Locator remediation (2026-12-04)

The stale value was copied literally from this document into the T1 evidence
for retry-04 and then retry-5. The evidence records cite this document as their
source, and the live register contains the same value at audit IDs 14 and 16.
The other four `made-runtime` work items currently have no evidence refs.

The old digest is reproducible from the Windows CRLF checkout bytes of
`runtime/coding_provider_v1.py` at commit
`cc0814c4be187fb7ca401f387419909d8472b8b7`: 22,069 bytes,
SHA-256 `6a1958027cee02877425a0d3c3c4e689d38c22c5c493aa0c99dd843e9cb452d1`.
That source file changed at `29e6ac0621a615752ebe74c111adf23bb693328d`
and was renamed to `provider_bridge/coding_provider.py` at
`83fdee7af121ea7ee458ddc6baf15027d32e6c30`. Thus the path should have been
migrated, and the old hash came from an obsolete revision; its provenance was
recoverable. The old range's `_relative_path` helper was only called for
`CodingEditV1.path`, not evidence-bundle entries.

The replacement locator is
`provider_bridge/cp_brief_translator.py#L10-L13@sha256:da191cc981f5dcf0c66d4026c002a69a432b6928c0562d6db040e4f1e70ccbd3`.
These lines state the exact provider-workspace-relative convention for
`evidence_bundle` paths. They were read from the clean MADE worktree on branch
`panel-parade-authorized-provider-transaction` at commit
`5fee97c1c876b3144b49fd89f6f7520318c9ea7b`; the file was 13,588 bytes in that
Windows checkout. The similarly named `provider_bridge/coding_provider.py`
range `L103-L112` was not selected: its helper is called only for proposed edit
paths, not evidence-bundle paths.

At the time of this investigation, no evidence ref was rewritten in the live
register: there was no `Assigned` `made-runtime` item for T1, retry-04 was
already `Active`, retry-5 was `Blocked`, and retry-6 registration was not yet
authorized. The replacement digest was recorded for a future authorized T1.

Retry-6 registration was subsequently authorized and completed through the
normal `Register.create` and T1 path. See `retry-06/` for the exact persisted
locator, audit linkage, four verification checks, and compiled brief. No lease
was granted and no provider was contacted.
