# Milestone 3 — Ordering Consistency (Control Plane)

## Scope and intended order

Reviewed Control Plane branch `panel-parade-final-lease-lifecycle-phase` at
`e5b11ecf0b30f0e1cd04d4e44b3398eda4ca3687`, including retry-6 evidence from
`5711d9e6dbb3634b5cb2a6b7bc729f67ae525532` and Milestone 2 artifacts in the reviewed HEAD.
The MADE comparison is its source at `dba93937b86d9aceb0c0d5c7786777f2dae756d1` and M3
reports at `6b41adb540e5f75ead60f337b7de91887b9108f8`.

Intended order: **Register → Evidence → Brief → Lease → Dispatch → Provider → Verification →
Write-back → Lease Closure**.

## Stage comparison

| Stage | Implementation and tests | M1/M2 evidence | Documentation and result |
|---|---|---|---|
| **Register** | CP `ProjectRegistry.register` and `Register.create` (`implementation/services/projects.py`, `services/register.py`). Tests: `test_register_and_state_machine.py::test_create_writes_creation_audit_entry`; `test_spike_schema_guards.py::test_project_registry_columns_and_no_delete`. Registration is necessary in the supported service path, but direct DB insertion remains possible and project IDs are not FK-bound. | Retry-6 snapshots identify `made-runtime` / `made-runtime-cp-authorized-doc-path-retry-6`; M2 `project-registration.json` and before/after snapshots identify `seek` and `sage` with separate workspace paths and work items. | ADR-006 §1.1 and `services/README.md` describe the registry/register. Distinct identity is confirmed for the artifacts; authenticated project ownership and a schema-enforced project relation are not. |
| **Evidence** | T1/T4/T7 append evidence refs linked to transition audit rows (`StateMachine._apply`, `_attach_evidence`). Tests: `test_register_and_state_machine.py::test_t1_requires_evidence_and_persists_it_against_the_transition_audit`; `test_brief_compiler.py::test_evidence_bundle_asserts_registered_locators_only`. These test persistence/projection and non-empty values, not path/hash resolution. | Retry-6 four checks record register persistence, non-empty bundle, actual MADE workspace resolution, and repeat digest. SEEK and SAGE each have their own four-check record and README locator/hash. | `Evidence-Spec.md` is DRAFT and describes typed/resolvable evidence and automatic verification. The frozen ADR says the brief bundle derives from register refs. The four checks were operator/orchestration checks; CP does not rerun them as a grant predicate. |
| **Brief** | `BriefCompiler.compile` projects the register, validates project/work match, builds `evidence_bundle`, and raises on malformed locator or missing verification clause for code/investigation. Tests: `test_brief_compiler.py::test_a_brief_is_byte_reproducible`, `test_evidence_bundle_asserts_registered_locators_only`, `test_briefs_are_compileable_only_for_items_of_their_project`, and `test_code_and_investigation_work_require_a_command`. No lease or non-empty evidence is required to compile. | Retry-6 stores pre-grant compiled brief/four checks and later lease-wrapped payload. M2 stores pre-grant checks and lease-wrapped payload separately for each project; each final payload has its own bundle ID. | ADR-006 §1.4 and §3 define the deterministic bundle. **M1/M2 evidence order:** pre-grant checks passed, followed by lease grant and final payload compilation. A later compile at grant time is useful to include the active budget/time, but it does not replace the earlier check. |
| **Lease** | CP `ReasoningLeases.candidates/grant` decides eligibility/order and writes the durable CP row. Tests: `test_leases.py::test_candidate_order_is_red_then_amber_then_green_oldest_first`, `test_only_large_reasoning_class_is_slot_eligible`, `test_one_active_lease_at_a_time_in_code_and_in_the_database`, `test_expired_leases_are_released_at_the_deadline`. CP grant does not require an already-compiled brief or evidence bundle. | Retry-6 was granted after its four checks (6 calls / 1,200,000 ms); SEEK was granted and closed before SAGE was granted on the same slot. The M2 sequence summary records distinct leases and no overlap. | ADR-006 §1.3 describes deterministic order and one active row. This is enforced in the supported CP grant and SQLite slot trigger; CP-to-MADE lease equivalence is not. |
| **Dispatch** | CP has no dispatch implementation. MADE's local `tools/spike/driver.py::run_spike` stages/grants through local Phase 9, reserves a task, constructs `CodingRequestV1`, then invokes its provider. Tests: MADE `tools/spike/tests/test_spike_driver.py::test_brief_drives_the_queue_and_the_provider_once` and `tools/phase9/tests/test_queue_leases.py::test_reservation_must_hold_the_active_lease`. Direct provider invocation bypasses that local route and does not validate CP's lease. | The retry-6/SEEK/SAGE payloads and reports show an operator/coordinator dispatch between CP grant and provider evidence. CP explicitly made no provider call. | The CP `PROVISIONING.md` and milestone reports document manual dispatch. The MADE M3 report commit `6b41adb5…` confirms the local driver is not the CP-authorized path. Dispatch is not a CP-enforced stage. |
| **Provider** | MADE `StrataCodingProviderV1.invoke` performs the network call. The Phase 9 driver sets an optional provider lease view, but the provider entry point itself does not require a live CP grant. MADE tests validate transport/provider identity and loopback constraints; they do not prove CP lease authorization. | Retry-6, SEEK, and SAGE each record one generated invocation and request metadata. M2 records the same shared endpoint and explicit timeout. | MADE `tools/spike/README.md` documents the local driver. The M1/M2 execution evidence is a record of these specific calls, not proof that every provider call passes the CP gate. |
| **Verification** | CP `StateMachine.transition` T5 checks state, supplied actor role, and non-empty evidence; it does not run the declared command or call `verification.adapter`. MADE `run_spike` runs the command only for `generated` output, after its queue result is committed. CP tests: `test_register_and_state_machine.py::test_worker_cannot_set_complete`, `test_full_lifecycle_accepted_with_one_audit_entry_per_change`; adapter tests in `test_verify_adapter.py` exercise a separate path. MADE driver tests verify successful/failure outcomes, but not verification-before-local-release. | Retry-6 records exact command and return code 0 before CP T4/T5. SEEK and SAGE similarly record target digest and passing command before CP completion. | State-Machine Spec §4 says T5 follows verification; Evidence-Spec §6 describes automatic verification, but it is a DRAFT. The successful manual artifacts satisfy their own stated checks; they do not make verification a runtime CP precondition. |
| **Write-back** | CP operator uses existing service calls to accrue usage, transition T4/T5, and release. There is no combined transaction or authenticated receipt consumer. The test-only `spike.final_phase.complete` validates a minimal JSON usage receipt and releases the CP lease but does not perform item T4/T5. Tests: `test_final_phase.py::test_complete_applies_made_usage_releases_and_allows_synthetic_contender` and mismatch/unconfirmed-receipt cases. | Retry-6 `transaction-record.json` and M2 per-project transaction/writeback records show measured usage, evidence, T4/T5 audit IDs, project totals, before/after snapshots, and final lease row. The verification/write-back occurred before explicit CP release in those records. | `services/README.md` documents individual APIs; no document describes an atomic, idempotent write-back service. The test harness's minimal receipt is not equivalent to the fuller manual write-back. |
| **Lease closure** | CP `ReasoningLeases.release` is explicit; `expire_stale` is an explicit caller-invoked pass. MADE local `QueueManager.commit_result` releases its own Phase 9 lease before the driver verifies generated output. Tests cover each local behavior separately. | Retry-6, SEEK, and SAGE show CP release after their verification and T4/T5 completion; the SEEK lease closed before SAGE grant. Retry-04 evidence shows explicit CP expiry. | CP service docs list allowed outcomes; no scheduler invokes expiry. The MADE local release is not CP release and occurs earlier than intended. |

## Confirmed order, deviations, and repeatability

**Confirmed for the successful manual evidence trails:** registration and T1 evidence precede
pre-grant locator/bundle checks; grant and lease-wrapped payload follow; the coordinator dispatches
to MADE; provider output is checked in the target workspace; verification passes; CP records T4/T5
and usage; CP explicitly releases. Retry-6 records T1 at 19:18:48Z, grant at 19:20:52Z, and
verification/T4/T5 at 19:26:09Z before release at 19:26:09.851598Z. SEEK closes at
19:55:02.720419Z before SAGE's 19:57:08.283793Z grant; SAGE verification/T5 precedes its
20:00:32.611668Z release. These records establish ordering for those runs.

**Implementation order is not one enforced sequence:**

1. The test-only CP `spike.final_phase.prepare` registers/seeds items and attaches T1 evidence,
   then grants a lease and compiles the brief. Its `test_prepare_restarts_with_same_cp_lease_and_brief`
   proves the CP SQLite lease/brief survive a reopen, but its code order is **Lease before Brief**.
   The M1/M2 pre-grant checks avoid this ordering in the actual authorized runs. This deviation is
   acceptable for that test-only persistence/contention harness, not a grant policy.
2. MADE's local `run_spike` reads a brief and constructs a local Phase 9 task/lease; it does not
   accept the full CP `lease` object. Its Phase 9 grant is not the CP grant. The direct M1/M2 path
   reports the CP lease ID, but the current local driver code does not establish that same live
   authority.
3. MADE's local order is provider call → queue result commit/local lease release → verification.
   That is out of order against the intended sequence. The M2/M1 CP release happened later, after
   external verification and CP state write-back, so the two closure events must not be conflated.
4. `spike.final_phase.complete` accepts a test receipt, accrues and releases the CP lease, then
   grants a synthetic contender; it does not run provider verification or CP T4/T5. Its test proves
   receipt shape and slot progression, not the full write-back/closure order.
5. MADE `test_kill_after_request_then_resume_from_the_on_disk_journal` expects two
   `spike.request.started` events after a kill and resume. A provider call can therefore be repeated
   without an exactly-once/idempotency guarantee. The CP M1 restart test proves CP's own durable
   lease/brief resume, not MADE Phase 9 lease persistence or deduplicated provider execution.

## Can a stage be skipped, reordered, or repeated?

| Stage | Current detection |
|---|---|
| Register | Supported services require a stored work item, but raw SQL can insert an item without a registered project because `project_id` is not an FK. |
| Evidence | T1/T4/T7 require a non-empty string, not a verified path/hash. Grant and brief compilation can proceed with no evidence (`evidence_gap: true`); a caller can therefore skip evidence before grant. |
| Brief | Not a precondition of CP grant. It can be omitted from a grant call; the MADE direct provider entry point can also be called without CP translation. |
| Lease | CP service/trigger prevents two active CP rows in the normal CP DB path. MADE's local driver has a separate local lease; direct `StrataCodingProviderV1.invoke` skips that gate. Raw SQL can also insert a lease outside candidate rules. |
| Dispatch/provider | Provider is an external MADE action, not invoked by CP. MADE's public provider call can bypass its queue driver; a kill/restart can repeat a request. |
| Verification | MADE skips command execution for non-generated outcomes. CP T5 does not execute a verifier; any non-empty evidence argument from a caller claiming role `verifier` is sufficient in its supported state-machine path. |
| Write-back | MADE handback can exist without CP receiving or persisting it. CP's successful milestone write-back is a manual procedure; no receipt/idempotency transaction binds all updates. |
| Lease closure | CP expiry is not automatic. `release` can be called separately from verification/state completion. MADE's separate local lease closes before verification. |

**Documentation mismatch and acceptable deviation:** frozen ADR-006 §7/§9 says there is no Run B,
whereas `implementation/spike/final_phase.py` and `test_final_phase.py` now provide a test-only
Run B byte comparison. The harness explicitly labels Run A token counts as estimated and Run B
token measurement as unavailable; it compares `reattach_bytes` with `brief_bytes`, not model
tokens. Treat this as a later test-phase extension, not evidence of a model-token reduction or a
change to the frozen architecture contract. The draft Evidence-Spec's machine verification and
resolvable-evidence rules are likewise broader than the implemented CP transition gate.

## Tests and checks performed for this report

- CP focused suite: 51 passed across register/state machine, CP leases, final-phase harness, and
  schema guards. These tests cover local rules but do not cover the demonstrated raw-SQL guard
  bypass, inter-system lease equivalence, or CP evidence verification at grant.
- MADE Phase 9/provider lease tests: 36 passed across `test_ollama_lease.py`,
  `test_strata_coding_provider.py`, and `test_queue_leases.py`.
- The MADE fixture test
  `tests/provider_bridge/test_cp_brief_translator.py::test_the_live_lease_envelope_is_consumed_byte_for_byte`
  was run separately and fails on stale fixture digest: expected
  `90ef29c8be8b1487189441276fec09c12c239d9e149930a5f30c968ab7138fe0`, actual
  `2b28b2b72de8178f37570cbc156564aa9c0b9ce6134801710ea50029d8e33954`. No source, test, or
  provider workspace files were changed; no provider was contacted.

## Overall disposition

The M1/M2 event records confirm the requested order for the specific authorized transactions.
The implementation does not enforce that order end-to-end: brief/evidence are not grant gates,
CP's lease is not validated at every provider entry, workspace/target are caller-selected,
verification is not tied to CP T5/release, and MADE's local queue closes before verification.
The cross-owner live lease, provider-entry gate, grant-bound target, and strict verification-before-
closure issues are **merge blockers** to an integrated CP-controlled runtime. The exact-budget
`>=`/`>` discrepancy and stale MADE fixture are **post-merge follow-ups**; Run B's byte-only,
token-unavailable comparison is an **accepted test-only deviation** from the frozen ADR.
