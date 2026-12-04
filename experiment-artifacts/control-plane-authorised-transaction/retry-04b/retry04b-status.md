# Retry 04 expiry and retry-5 preparation

**Retry-04 expired normally; retry-5 has a fresh evidence-backed grant. No MADE handoff or provider call has occurred.**

- Retry-04 lease `lease-made-runtime-cp-authorized-doc-path-retry-4-1` expired at `2026-12-04T17:31:22.924340+00:00` with outcome `expired`; usage remains 0 calls / 0 ms.
- The ordinary regrant attempt returned `LookupError: no slot-eligible work` because work items with lease history are excluded from candidates.
- Retry-5 work item `made-runtime-cp-authorized-doc-path-retry-5` is Active with the approved T1 locator. Lease `lease-made-runtime-cp-authorized-doc-path-retry-5-1` grants 6 calls / 1,200,000 ms and expires at `2026-12-04T17:51:54.299221+00:00` (20 minutes after grant).
- The 1,200,000-ms wall-clock budget is a Control Plane scheduling parameter, not a Contract v1 constant. Attempts 1–4 used 600,000 ms. The provider request timeout is recorded separately as 120,000 ms.
- T1 evidence persistence and lease-lifecycle remediation are committed in `60a2163d185aab79fb7a593d7e91719e3b9daf12`; manifest/blob alignment is committed in `088906fb5dbf96431609ef3e4120497bea84f34b`.
- The fresh brief is 1,847 canonical bytes, bundle ID `4e4cfa06774e14290bdf04ba87adf7c53cf4ae81a8e09457a4566ec1a2f667ca`, with one evidence entry and `evidence_gap: false`.
- `open_exceptions` has 4 entries: three identical `LONG_TERM_BLOCK` projections from separate blocked work items, plus one `PROGRESS_GAP` for retry-04. The compiler projects each open ledger record as `{kind, age_min}` without a work ID, so the three long-term blocks are indistinguishable and all show age 0. This is recorded as a projection-fidelity observation only.
- No MADE handoff or provider call occurred.

See `made-input.json`, `transaction-record.json`, `retry04-grant-refusal.json`, `retry5-t1-evidence.json`, and the registry snapshots.
