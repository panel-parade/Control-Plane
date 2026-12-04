# Transaction proof summary

**Overall status: PARTIALLY PASSED**

The CP grant and persisted lease are proven. CP produced the authorized
`cp-brief-v1` payload, and MADE verified that exact payload and made one real
Strata call. CP recorded the actual handback by accruing 1 call and 2,426 ms
and moving the work item `Assigned → Active → Blocked`. These stages do not
prove a provider edit or verification.

The provider returned `provider_unavailable` (`ConnectError: All connection
attempts failed`). No file was edited, the target digest was unchanged, and
verification was `not_run`. Per Intent Owner context, Strata's loopback was
unreachable while its model server was downloading; that availability
explanation is not independently verified by this package.

CP attempted the exact lease outcome `failed`; the existing API rejected it
with `ValueError: unknown lease outcome: 'failed'`. The supported lease
outcomes are `completed`, `parked`, `over_budget`, and `expired`; no mapping was
made. The lease remains unreleased, with no outcome. The grant deadline was
`2026-12-04T14:51:55.852881+00:00`; a read-only registry check at
`2026-12-04T14:59:10.674055+00:00` still reported the lease active, with
`released_at=null` and `outcome=null`. Lease closure was rejected, so this
transaction is not complete.

The CP transaction ID is the lease ID
`lease-made-runtime-cp-authorized-doc-path-1`; MADE's handback transaction ID
is the work ID `made-runtime-cp-authorized-doc-path`. The result is correlated
by the matching lease, project, and work IDs.

## Evidence

- CP grant and persisted grant state: `lease-grant.json`,
  `grant-result.json`, `registry-after-grant.db`.
- CP brief and exact authorized handoff: `cp-brief.json`, `made-input.json`.
- MADE call, failure, and verification-not-run evidence:
  `made-evidence/execution-evidence.json`,
  `made-evidence/made-handback.json`,
  `made-evidence/provider-transport.json`,
  `made-evidence/verification.json`.
- CP write-back, exact release rejection, and transition details:
  `writeback-result.json`, `failure-writeback.md`.
- Registry before and after the CP write-back:
  `registry-before-failed-handback.db`,
  `registry-after-failed-handback.db`.

No retry, replacement transaction, source change, or lifecycle change was made.
