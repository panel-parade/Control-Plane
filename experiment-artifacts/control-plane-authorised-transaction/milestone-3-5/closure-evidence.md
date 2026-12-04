# Milestone 3.5 — Control Plane closure evidence

## Scope and revisions

Control Plane branch: `panel-parade-final-lease-lifecycle-phase`.

- A7 registry integrity: `a8c7a5cea4b8b9e187248607078a179db5a07984`.
- A8 verification-gated completion and A3 authorised-scope builder/tests: `8bd4c5c7e0ccaf1cd25b89361fb0fa74bba6ef3b`.
- This work changed no MADE files, provider paths, brief schema, evidence-register shape, ADRs, or product dispatch code. One MADE dispatch attempt was made as authorized; its scope gate rejected the workspace before any provider HTTP request.

## A7 — Registry integrity

Resolved in A7. `Register.create` rejects an unregistered project. Schema triggers enforce immutable work-item project ownership and project/work-item consistency for leases, evidence, investigations, escalations, metrics, and observations (while preserving the intentional cross-project observation reference). `register_guard` is immutable and cannot authorize writes. State changes require the latest matching transition audit row; the service now inserts the audit before updating state so both writes remain in one transaction.

The accepted bypass attempts are captured in `rejected-attempts.json`: a cross-project lease insert, a `register_guard` flip, and a direct completion without audit lineage all fail with their SQLite trigger messages. Coverage includes `test_project_work_lease_and_evidence_ownership_must_match`, `test_direct_state_write_is_prohibited`, `test_complete_without_a_matching_transition_audit_is_rejected`, and the other ownership/guard cases in `test_spike_schema_guards.py`.

## A8 — Verification-gated completion

Resolved for the Control Plane service and schema paths. T5 now requires a typed `VerificationResult` with a timestamp, `PASS` status, non-empty checked evidence, and checked references contained in the evidence supplied to T5. Untyped, failed, empty, malformed, or mismatched verification is rejected without changing state. A typed failed result is still recorded through `verification_failed` as a `VERIFICATION_FAILURE` audit while the item remains `Claimed Complete`; it cannot produce `Complete`. Lease outcome vocabulary, including `blocked` and `failed`, was not changed.

`verification_results` is linked to the work item and transition audit, append-only, and the state trigger requires a passing result with checked evidence for `Complete`. Tests include `test_t5_rejects_untyped_and_failed_verification`, `test_t5_requires_passed_typed_result_and_records_its_evidence`, `test_raw_t5_audit_without_passing_verification_is_rejected`, and `test_verification_failure_keeps_claimed_complete_and_audits_once`. The fourth rejected attempt in `rejected-attempts.json` records that a typed `FAIL` returns `VERIFICATION_FAILURE` and leaves the item `Claimed Complete`.

The local SQLite database does not authenticate an issuer or verifier against a principal with unrestricted database-file access. The accepted deployment boundary is recorded verbatim below; no multi-user or hostile-host guarantee is claimed.

## A3 — Control Plane authorised scope

`implementation/spike/final_phase.py` now provides `authorised_scope`, `build_made_input`, and `made_input_digest`. The scope is a top-level `authorised_scope` object, derived from the registered project `repo_path` and the lease-owned work item's `done_criterion`. The builder requires the exact persisted active CP lease, a matching brief, canonical brief bytes and bundle hash, and a non-empty evidence bundle with `evidence_gap=false`. Scope is excluded from the brief and included in the canonical made-input digest.

The generated `made-input.json` demonstrates the envelope shape using disposable SQLite data and a synthetic project. Its workspace root is `C:\\cp-test-only\\scope-project`, its target is `docs/controlled.txt`, and its brief contains one synthetic locator. That locator was not resolved against a provider workspace; this is shape/derivation evidence only, not a dispatch or provider verification. `test_authorised_scope.py` covers top-level placement, digest sensitivity, exact active-lease binding, evidence-gap rejection, absolute-root validation, root canonicalization, missing/absolute/traversing targets, and target normalization.

## Milestone 3.5b — Operational scoped dispatch

The lifecycle runner now uses `build_made_input` in `prepare()` and persists `made-input.json` plus the canonical scope digest in `dispatch.json`; it no longer produces or consumes `lease-request.json`. The live `complete()` path recomputes that digest from the persisted CP lease, brief and scope before accepting MADE output. It verifies the returned target remains within the scope, checks the reported digest against target bytes and the declared exact content, records typed CP verification, accrues measured usage, and closes the lease with the corresponding outcome.

The real candidate uses project `seek`, provider workspace `/home/wildo/projects/SEEK`, and target `docs/milestone-3-5b-scope-proof.txt`. CP resolves `README.md` through the verified WSL workspace mapping, computes its SHA-256 from the bytes read, and records the locator at T1. The target was absent while preparing and its existing `docs` parent was confirmed, so creation is within the declared workspace. The exact envelope, lease, bundle, digest and evidence locator are in `live-dispatch/`.

The declaration remains inferred from backticked path tokens before `| verify:` in `done_criterion`; the work-item schema has no dedicated target field. This limitation is documented, intentionally not redesigned. Root and target checks are lexical at the CP boundary; MADE remains responsible for enforcing the declared scope during provider execution.

The first authorized dispatch used `MADE_STRATA_BASE_URL=http://127.0.0.1:47831/v1` and `timeout_ms=120000`. MADE rejected it before registry/provider execution with `DispatchAuthorizationError: authorised workspace root cannot be resolved`: its Windows process resolved the CP-granted POSIX root `/home/wildo/projects/SEEK` as a Windows path and did not map it to the verified WSL UNC workspace. No provider HTTP request occurred (`provider_elapsed_ms=null`, zero calls); dispatch-driver elapsed time was 399 ms. This is successful A3 rejection evidence, not an A3 defect: the granted root was unresolvable in that execution namespace, so the gate correctly refused dispatch. The raw CRLF stdout, handback, CP payload, and blocked write-back are preserved in `live-dispatch/`.

The Control Plane applied that explicit rejection to the same active lease, verified the registered README anchor was unchanged, confirmed the target remained absent, accrued zero calls / zero milliseconds, and released lease `lease-seek-milestone-35b-scope-proof-01-1` as `blocked` at `2026-12-04T21:40:39.538642+00:00`. The work item remains `Active`; no verification result or provider result exists, and the project budget remains zero. The CP write-back records this blocked disposition, not a successful provider lifecycle. No retry or path remapping was performed on the first attempt; the subsequent attempt uses a new candidate and WSL execution host per the later Intent Owner ruling.

Following the Intent Owner's ruling to execute under WSL without translation, a fresh candidate `seek-milestone-35b-scope-proof-02` was registered in the same SQLite database. This new work ID is required because `ReasoningLeases.candidates()` deliberately excludes any work item with prior lease history; the one-shot-per-work-item invariant and original blocked history were preserved. Control Plane reread the actual workspace README, recomputed SHA-256 `d80a251e6720a103106b7648288454814dd08c125fddbf4fa0138e8e4ff8860d`, and attached the fresh T1 evidence at audit 4. Exactly one new 6-call / 1,800,000-ms lease was granted: `lease-seek-milestone-35b-scope-proof-02-1`, deadline `2026-12-04T22:13:10.313643+00:00`. Its canonical envelope is in `live-dispatch-retry-02/`, with the same workspace and single target. The WSL-hosted MADE dispatch and its write-back are pending; no second dispatch has been attempted by Control Plane.

The initial envelope transcription in the coordinator handoff did not preserve the exact file bytes. MADE detected the reconstructed copy's 2,249-byte size and mismatched SHA-256 prefix before feeding any bytes to the driver, deleted that copy, and did not dispatch it. Control Plane then supplied the full commit hash; MADE verified the authoritative committed payload as 2,251 bytes with SHA-256 `f0ed91c4f536c3df066a4cdeb79c8af316b499b5d36e059fd248d94229584294` and matching canonical digest before proceeding. The correction introduced no provider contact or additional dispatch; details are in `live-dispatch-retry-02/handoff-validation.json`.

## Intent Owner ruling

> "Unsigned but integrity-bound dispatch envelopes are accepted for the single-trusted-host deployment model used in this programme. Issuer authentication is recorded as future hardening work and is not a merge blocker for the current experimental capability. This ruling applies only to the current local single-host architecture. No claim is made regarding multi-user, multi-host or adversarial environments."

This ruling applies to this experimental capability only and is recorded here without amending any ADR.

## Validation and disposition

`python -m pytest -q test-harness\\tests` completed with **953 passed** after the follow-up candidate path and shared-database write-back support. `git diff --check` reported no whitespace errors.

No unresolved A7 or A8 service/schema failure was observed. CP workspace resolution, scoped payload generation, restart reproducibility, target verification, blocked-result write-back and lease closure are covered by the runner and tests. The first dispatch rejection and closure are complete A3 rejection evidence. A new, distinct candidate and lease are prepared in the same database per the Intent Owner ruling; one WSL-hosted MADE dispatch is still pending. Issuer authentication remains future hardening under the ruling above.

PROJECT: Control-Plane
TYPE: Milestone 3.5b dispatch evidence
STATUS: First scope rejection recorded; fresh WSL-scoped lease granted, awaiting dispatch/write-back
REQUEST: Wire, dispatch once, and record the scoped Control Plane → MADE lifecycle
CONTENT: First CP lease closed blocked with zero usage; second work item/lease is active in the same DB, preserving the one-shot-per-work-item invariant.
