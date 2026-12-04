# Milestone 3.5 — Control Plane closure evidence

## Scope and revisions

Control Plane branch: `panel-parade-final-lease-lifecycle-phase`.

- A7 registry integrity: `a8c7a5cea4b8b9e187248607078a179db5a07984`.
- A8 verification-gated completion and A3 authorised-scope builder/tests: `8bd4c5c7e0ccaf1cd25b89361fb0fa74bba6ef3b`.
- This work changed no MADE files, provider paths, brief schema, evidence-register shape, ADRs, or product dispatch code. No provider request or MADE dispatch was made.

## A7 — Registry integrity

Resolved in A7. `Register.create` rejects an unregistered project. Schema triggers enforce immutable work-item project ownership and project/work-item consistency for leases, evidence, investigations, escalations, metrics, and observations (while preserving the intentional cross-project observation reference). `register_guard` is immutable and cannot authorize writes. State changes require the latest matching transition audit row; the service now inserts the audit before updating state so both writes remain in one transaction.

The accepted bypass attempts are captured in `rejected-attempts.json`: a cross-project lease insert, a `register_guard` flip, and a direct completion without audit lineage all fail with their SQLite trigger messages. Coverage includes `test_project_work_lease_and_evidence_ownership_must_match`, `test_direct_state_write_is_prohibited`, `test_complete_without_a_matching_transition_audit_is_rejected`, and the other ownership/guard cases in `test_spike_schema_guards.py`.

## A8 — Verification-gated completion

Resolved for the Control Plane service and schema paths. T5 now requires a typed `VerificationResult` with a timestamp, `PASS` status, non-empty checked evidence, and checked references contained in the evidence supplied to T5. Untyped, failed, empty, malformed, or mismatched verification is rejected without changing state. A typed failed result is still recorded through `verification_failed` as a `VERIFICATION_FAILURE` audit while the item remains `Claimed Complete`; it cannot produce `Complete`. Lease outcome vocabulary, including `blocked` and `failed`, was not changed.

`verification_results` is linked to the work item and transition audit, append-only, and the state trigger requires a passing result with checked evidence for `Complete`. Tests include `test_t5_rejects_untyped_and_failed_verification`, `test_t5_requires_passed_typed_result_and_records_its_evidence`, `test_raw_t5_audit_without_passing_verification_is_rejected`, and `test_verification_failure_keeps_claimed_complete_and_audits_once`. The fourth rejected attempt in `rejected-attempts.json` records that a typed `FAIL` returns `VERIFICATION_FAILURE` and leaves the item `Claimed Complete`.

Accepted trust boundary: this is a local SQLite programme database. A principal with unrestricted write access to the database can fabricate mutually consistent audit and verification rows; the schema does not authenticate the identity or provenance of a verifier. The enforced guarantee is against untyped/service-path completion and ordinary direct state changes, not a hostile database-file owner.

## A3 — Control Plane authorised scope

`implementation/spike/final_phase.py` now provides `authorised_scope`, `build_made_input`, and `made_input_digest`. The scope is a top-level `authorised_scope` object, derived from the registered project `repo_path` and the lease-owned work item's `done_criterion`. The builder requires the exact persisted active CP lease, a matching brief, canonical brief bytes and bundle hash, and a non-empty evidence bundle with `evidence_gap=false`. Scope is excluded from the brief and included in the canonical made-input digest.

The generated `made-input.json` demonstrates the envelope shape using disposable SQLite data and a synthetic project. Its workspace root is `C:\\cp-test-only\\scope-project`, its target is `docs/controlled.txt`, and its brief contains one synthetic locator. That locator was not resolved against a provider workspace; this is shape/derivation evidence only, not a dispatch or provider verification. `test_authorised_scope.py` covers top-level placement, digest sensitivity, exact active-lease binding, evidence-gap rejection, absolute-root validation, root canonicalization, missing/absolute/traversing targets, and target normalization.

The existing lifecycle runner still emits its legacy `lease-request.json`; it is not wired to dispatch through `build_made_input`. Its seeded candidate has a relative registry path and no declared target, so it cannot safely produce this scope without changing the prior seed or inventing a target. This is a remaining integration requirement before any real CP-to-MADE dispatch; it was not hidden by falling back to an unscoped payload. The target declaration is currently recognized from backticked path tokens in the task text before `| verify:` because the work-item model has no dedicated target-path field. Root and target checks are lexical; symlink resolution and provider-side enforcement belong to MADE and were not exercised here.

## Validation and disposition

`python -m pytest -q test-harness\\tests` completed with **949 passed**. The earlier focused run covering scope, register/state machine, vertical slice, verification, and transition-table tests completed with **790 passed**. `git diff --check` reported no whitespace errors before the implementation commit.

No unresolved A7 or A8 service/schema failure was observed. The A3 scope builder and its tests are implemented, but automatic use by the legacy lifecycle runner remains a pre-dispatch integration requirement. Provider-side scope enforcement, actual workspace resolution, and live provider execution were not tested and remain MADE-side work; no claim is made that this CP-only change enforces them.

PROJECT: Control-Plane
TYPE: Milestone 3.5 closure evidence
STATUS: A7/A8 implemented; A3 scope builder tested; dispatch integration remains
REQUEST: Harden registry integrity, gate completion on verification, and declare CP authorised scope
CONTENT: Local commits `a8c7a5c` and `8bd4c5c`; 949 tests passed; no MADE dispatch or provider contact.
