# Control Plane Authorised Transaction — lifecycle evidence report

## Observed Behaviour

The fresh CP registry snapshot records project `made-runtime` and work item
`made-runtime-cp-authorized-doc-path` as `Assigned`, `reasoning_class: large`,
with no registered evidence refs. `ReasoningLeases.candidates()` returned it as
the sole candidate. The CP compiler produced a diagnostic `cp-brief-v1` with
`evidence_bundle: []` and `evidence_gap: true`; its canonical size is 1,449
bytes and its digest is
`761abaa0a1bc6cab7747f24ab2565c5f8faee677d23494502a9e566a05bcc533`.
These values are preserved in `registry-snapshot.json` and
`brief-candidate.json`.

No grant request was made for this exact registry row: the snapshot explicitly
records `lease_granted: false`, and its diagnostic reason is that no MADE
handoff was produced. Therefore this run has no lease ID, grant timestamp, or
deadline, and no MADE execution, file modification, verification, or CP
write-back. Do not treat those unattempted stages as impossible based only on
this run.

The grant implementation does not read or validate the brief or its evidence
bundle. It selects a candidate and inserts the lease. Existing test
`test_candidate_order_is_red_then_amber_then_green_oldest_first` creates
large items without evidence refs and calls `grant()` successfully
(`test-harness/tests/spike/test_leases.py`, lines 34–38 and 77–91). This is
direct evidence that the general grant path accepts a no-ref candidate; the
specific transaction row's grant remains unattempted.
The transition tests verify refs are attached for T4/T7 and that failed
verification appends evidence while leaving the item `Claimed Complete`
(`test-harness/tests/state_machine_v02/test_transition_table.py`, lines 122–125
and 140–147; `test-harness/tests/register/test_register_and_state_machine.py`,
lines 123–135).

## Root Cause Assessment (implementation matches design vs diverges)

**Classification: requirements/documentation mismatch; not a configuration
issue, and not an established defect against the frozen contract.** The
immutable, accepted authority is ADR-006, marked
`Accepted — FROZEN` (`architecture/ADR-006-One-Slot-Two-Projects-Spike-Contract.md`,
line 3). Contract v1 makes `large` work slot-eligible (lines 37–42), defines
the evidence fields in the brief (lines 60–74), and says evidence-bundle entries
come from `evidence_refs` (lines 133–135). It does not require the bundle to be
non-empty before grant; the brief explicitly carries `evidence_gap` (lines
68–70).

Implementation details:

- `Register.create` inserts the work item in `Assigned` and its `CREATE` audit
  row; it has no evidence argument or evidence-ref insert
  (`implementation/services/register.py`, lines 83–123).
- T1 is `Assigned` → `Active` and requires an activity reference; T4 is
  `Active` → `Claimed Complete` and requires an evidence reference; T7 is
  `Assigned` → `Claimed Complete` for an Intent Owner decision
  (`implementation/services/state_machine.py`, lines 42–60; matching draft
  transition table in `specifications/State-Machine-Spec.md`, lines 24–31).
  `_attach_evidence` is called by T4/T7 and by `verification_failed`, which
  only accepts an item already in `Claimed Complete`
  (`implementation/services/state_machine.py`, lines 177–178, 182–205,
  206–240, 242–254).
- Lease candidates require `reasoning_class='large'`, state `Assigned` or
  `Active`, an active project, and no previous lease; no evidence predicate is
  applied (`implementation/services/leases.py`, lines 26, 88–115). `grant()`
  uses the first candidate and inserts the lease without a brief/evidence check
  (lines 117–153).
- The compiler derives `evidence_gap` from whether refs are empty and makes
  `evidence_bundle` from those refs
  (`implementation/briefs/compiler.py`, lines 116–121 and 171–192).

There is a documentation divergence, but the relevant evidence document is
explicitly **DRAFT**: `specifications/Evidence-Spec.md` says evidence may be
attached while an item is `Active` or `Claimed Complete`, and that attachment
alone does not change state (lines 3, 36–40). The current state-machine service
has no attach-only operation for an `Active` item. The CLI documentation
instead says evidence supplied on T1 is not stored, but its assertion that only
T4/T7 attach refs is incomplete: `verification_failed` also appends refs while
the item remains `Claimed Complete` (`implementation/cli/README.md`, lines
45–47; `implementation/services/README.md`, lines 28–31;
`implementation/services/state_machine.py`, lines 206–240). None of these
implemented attachment paths accepts an `Active` item and leaves it eligible.
Thus implementation behavior matches frozen Contract v1 on grant eligibility
and brief shape, while not implementing the draft Evidence-Spec attachment
rule. The approved design does not establish that the draft rule is binding,
so this report does not call that divergence an implementation defect.

## Capability Assessment

**Can a genuine Control Plane Authorised Transaction occur under the current
documented lifecycle?** Not as the requested evidence-backed, real-provider
transaction under the current implemented lifecycle. CP can select and grant
the `Assigned`/`large` item even when the compiled brief reports an empty bundle
and `evidence_gap: true`; the grant path itself does not reject that condition.
This is supported by the code path and the existing no-ref grant test cited
above. The exact grant request for this transaction was not attempted, so its
actual lease row and timestamps remain unproven.

However, the transaction mission requires a CP brief with provider-workspace-
relative evidence paths and an `item_4_edit_scope` before MADE is dispatched.
Neither a non-empty bundle nor `item_4_edit_scope` is a requirement or field in
frozen Contract v1; those are standing programme handoff constraints. The
current service paths
cannot attach such refs to this item while it remains lease-eligible: T1
records activity but stores no refs; T4 attaches refs only when claiming the
work delivered, moving it out of the eligible states; T7 is a decision-item
path and also exits `Assigned`. The draft Evidence-Spec's attach-while-Active
rule is not implemented. Accordingly, a grant plus a brief is supported with
an empty bundle, but the required evidence-backed brief, MADE edit/verification,
and CP write-back chain has not been demonstrated and cannot be assembled from
the currently available CP paths without bypassing them.

Pre-execution evidence is **not required by the frozen ADR-006 Contract v1**.
The contract lists `evidence_gap` and `evidence_bundle` but does not state a
non-empty pre-grant condition. T1 requires an activity reference in the draft
State Machine Spec; T4 requires evidence when work is claimed complete. The
separate requirement for evidence paths in the MADE handoff is a programme
constraint imposed for this transaction. It conflicts with the implemented
T4/T7-only evidence attachment behavior, and the draft Evidence-Spec itself
describes an Active-state attachment capability that the implementation lacks.

## Recommendation

**FAIL** — the requested full evidence-backed transaction is not possible
through the current documented CP paths without bypassing them. This is not a
finding that `ReasoningLeases.grant()` rejects an empty evidence bundle: it
does not check the bundle, and the exact grant for this row was not attempted.
The failure is specifically the inability to supply the required pre-execution
evidence-backed brief through the current implemented lifecycle. No milestone
pass is claimed.

## Provisioning and preserved evidence

The registry is a fresh database initialized with CP's
`implementation/schema/schema.sql` through `schema.db.open_programme_db`, then
populated through `ProjectRegistry.register` and `Register.create`. No prior
experiment database or seed fixture was reused. The full declaration and
absolute database path are in `PROVISIONING.md`; the exact registered state and
CP diagnostic brief are in `registry-snapshot.json` and `brief-candidate.json`.
At the time of this original diagnostic report, no source, schema, test, ADR,
MADE workspace, or registry state was changed. Later authorized registry
transitions are documented below and preserved in before/after snapshots.

## Post-report authorized remediation

The findings above describe the implementation and registry state at the time
of the original report. Afterward, the Intent Owner authorized persisting T1
activity evidence through the existing append-only `evidence_refs` model and
adding explicit `blocked` and `failed` lease-release outcomes. The implementation
now attaches T1 refs to its transition audit, and the lease schema migration
preserves prior lease records while extending the outcome check. The brief
compiler projection and T4/T7/verification-failure behavior remain unchanged.

The retry-03 lease was subsequently closed through
`ReasoningLeases.release(..., "blocked")`, retaining its 1 call / 13,792 ms.
Retry-04 was registered and activated through T1 with the approved
`runtime/coding_provider_v1.py#L100-L109` locator, then expired normally.
`ReasoningLeases.grant()` refused a second lease for that same item because
candidate selection excludes all work with lease history. Retry-5 was then
registered as a new work item with the same criterion and locator, activated
through T1, and granted. Its exact CP-compiled MADE input has a one-entry
`evidence_bundle`, `evidence_gap: false`, bundle ID
`4e4cfa06774e14290bdf04ba87adf7c53cf4ae81a8e09457a4566ec1a2f667ca`, and
1,847 canonical bytes. The retry-5 Control Plane wall-clock scheduling budget
is 1,200,000 ms (20 minutes), distinct from the explicitly recorded 120,000-ms
provider request timeout; prior attempts used 600,000 ms. See `retry-04/` and
`retry-04b/` for the grant and expiry/refusal evidence.

At retry-5 compilation, `open_exceptions` contained four entries: three
identical `LONG_TERM_BLOCK` projections from separate blocked work items and
one `PROGRESS_GAP`. `BriefCompiler._open_exceptions()` emits one `{kind,
age_min}` object per open ledger record without a work ID, so the three
long-term-block entries are indistinguishable. This is recorded as a
projection-fidelity observation only; neither the compiler nor the ledger was
changed.

The Intent Owner dispatched retry-5 to MADE. MADE verified the exact payload,
confirmed the loaded `iq3_xxs` model, and made one real Strata invocation at
the explicit 120,000-ms request timeout at `http://127.0.0.1:47831/v1`. The
provider returned HTTP 200 with outcome `generated` and proposed one edit.
MADE did not apply it because the
brief's `runtime/coding_provider_v1.py` evidence path was absent from its
workspace and the declared SHA-256 could not be verified; the edit therefore
was not evidence-justified. CP verification then failed (exit 1,
`AssertionError`), and `README_runtime.md` remained at digest
`6820e2a878679ae7c19760a26c6751b7df5f2bd8e82007f0878f76b275bca8bb`. This is
a downstream evidence-locator blockage, not a provider failure.

CP wrote the handback to the same registry: accrued 1 call / 17,100 ms,
transitioned retry-5 from Active to Blocked with the exact locator and
verification reason, then explicitly released
`lease-made-runtime-cp-authorized-doc-path-retry-5-1` as `blocked` at
`2026-12-04T17:40:25.324746+00:00`. Final lease usage is 1 call / 17,100 ms;
the project totals are 3 calls / 33,318 ms, and there is no active lease.
No retry-6 was created and CP made no provider request. The copied MADE
evidence includes the 10-entry source manifest; every entry was verified
against its committed Git blob and is preserved under `retry-05/made-evidence/`.

The original locator was stale in the execution tree and its hash provenance is
now recovered. The expected digest
`6a1958027cee02877425a0d3c3c4e689d38c22c5c493aa0c99dd843e9cb452d1` is the
CRLF working-tree hash of `runtime/coding_provider_v1.py` at commit
`cc0814c4be187fb7ca401f387419909d8472b8b7` (22,069 bytes). The file changed
at `29e6ac0621a615752ebe74c111adf23bb693328d` and was renamed to
`provider_bridge/coding_provider.py` at `83fdee7af121ea7ee458ddc6baf15027d32e6c30`.
The locator was carried forward from that obsolete source revision and should
have been migrated; this was not a lost hash chain. See the corrected
`retry-05/provider-locator-provenance.json` and `locator-remediation/`.

The replacement is
`provider_bridge/cp_brief_translator.py#L10-L13@sha256:da191cc981f5dcf0c66d4026c002a69a432b6928c0562d6db040e4f1e70ccbd3`.
It was read and hashed from the clean actual MADE session worktree at
`5fee97c1c876b3144b49fd89f6f7520318c9ea7b`, 13,588 Windows-checkout bytes.
Two identical `python -c` runs produced the same byte count and SHA-256. The
suggested `provider_bridge/coding_provider.py` helper is not used for evidence
paths; its call site validates proposed edit paths only.

The live Control Plane register still holds the old locator for retry-04 and
retry-5. No corrected ref was written: all `made-runtime` items are Blocked or
Active, and T1 (the permitted evidence-appending transition for an execution
item) requires `Assigned`. Creating a new item is not authorized before retry-6,
and T4 would misstate task completion. The corrected digest is prepared for the
next authorized T1 registration, without changing the database.

### Subsequent retry-6 registration

The preceding status describes the register before the Intent Owner authorized
retry-6. CP then registered
`made-runtime-cp-authorized-doc-path-retry-6` and carried the exact replacement
locator through T1. The item is `Active`; audit ID 19 records the
`Assigned`-to-`Active` transition by `made-coding-provider`, with evidence ref
sequence 1. The live row is unchanged except for this newly authorized work
item; retry-04, retry-5, and other historical entries were not rewritten.

The compiled canonical brief is 1,938 bytes, bundle ID
`4978267dad41b70f581b90ac847e9d42a910b918b01e9b1e938a9a841b41c09c`,
`evidence_gap: false`, with one `provider_bridge/cp_brief_translator.py`
evidence entry. The exact canonical bytes are committed at
`retry-06/cp-brief.json`. The four checks passed: evidence and audit are
persisted; the brief has the evidence bundle and no gap; the locator resolves
inside MADE's actual worktree at the recorded HEAD; and two exact command runs
reproduce the file digest. At this checkpoint no lease had yet been granted.

The Intent Owner then authorized a lease grant. CP granted
`lease-made-runtime-cp-authorized-doc-path-retry-6-1` for 6 calls /
1,200,000 ms at `2026-12-04T19:20:52.172003+00:00`, with deadline
`2026-12-04T19:40:52.172003+00:00`. The wall-clock budget is a Control Plane
scheduling parameter, not a Contract v1 constant. CP recompiled the brief at
the grant time and created the lease-wrapped payload:
`retry-06/made-input.json`. Its brief bundle is
`ccb77c75dbaae1e455a4150c28b8f0d42cae8ab28eb7e1a4acec5f1a682231c0`,
with 1,939 canonical bytes; the complete wrapper is 2,660 bytes on disk.
Provider request timeout is explicitly recorded as 120,000 ms, distinct from
the 60,000-ms default. No provider contact or MADE handoff occurred.

### Retry-6 completed end-to-end

After the lease-wrapped payload was committed, the Intent Owner dispatched it
to MADE. MADE's source commit was
`4dc8b2665b289c404eb19884f13a07b82de7be2a`; all 12 entries in its source
manifest were verified against committed Git blobs and copied under
`retry-06/made-evidence/`. The provider readiness check returned HTTP 200 with
`iq3_xxs` loaded. Exactly one Strata invocation at the explicitly configured
120,000-ms timeout returned HTTP 200 / `generated`; measured provider elapsed
time was 18,901 ms. MADE verified the evidence locator, applied the README
edit, and ran the exact CP verification command successfully (exit 0).

The exact handback was `completion_status: completed`,
`verification_outcome: true`, 1 used call, target `README_runtime.md`, and
resulting digest
`3636288119b7dcf7f97b8f846d216db72e251f55b91eb6330d4060b1cd64d229`. CP
accrued 1 call / 18,901 ms, transitioned through T4 (`Active` to `Claimed
Complete`, audit 20) and T5 (`Claimed Complete` to `Complete`, audit 21), then
released `lease-made-runtime-cp-authorized-doc-path-retry-6-1` explicitly as
`completed` at `2026-12-04T19:26:09.851598+00:00`. Final lease usage is 1 call
/ 18,901 ms; registry state is `Complete`; project totals are 4 calls /
52,219 ms; there is no active lease. This is the first completed end-to-end CP
authorized transaction. No retry-7 was created, CP made no provider request,
and CP made no write to MADE's workspace. The exact transition, evidence refs,
lease row and registry snapshots are in `retry-06/transaction-record.json` and
`retry-06/writeback-result.json`.
