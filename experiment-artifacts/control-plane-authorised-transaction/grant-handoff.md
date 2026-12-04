# CP grant and MADE handoff

Status: CP grant observed; MADE execution pending. The earlier `evidence-report.md`
records the pre-grant assessment and is superseded for this transaction by this
authorized empty-bundle handoff.

## Transaction and authority

- Transaction ID: `lease-made-runtime-cp-authorized-doc-path-1` (the CP lease ID).
- CP authority: `services.leases.ReasoningLeases.grant(provider_id="strata")`.
- CP registry: `state/control-plane-authorised-transaction.db`; the active
  transaction row is also preserved as `registry-after-grant.db`.
- Project/work item: `made-runtime` /
  `made-runtime-cp-authorized-doc-path`.
- Authorized target: provider-workspace-relative `README_runtime.md`.
- Objective from the registered done criterion: document that coding-provider
  evidence paths are resolved relative to the provider workspace root.
- Expected outcome: the exact verification command in the CP brief exits 0.
- The CP brief has an empty `evidence_bundle` and `evidence_gap: true`, as
  explicitly accepted for this transaction. No evidence refs were manufactured.

## Observed grant

`ReasoningLeases.candidates()` returned this sole candidate while the item was
`Assigned` and `large`; `ReasoningLeases.grant()` returned the lease below, and
the same row was read back as the active lease from the registry database.

- Lease ID / transaction ID: `lease-made-runtime-cp-authorized-doc-path-1`.
- Provider: `strata`.
- Budget: 6 calls / 600,000 ms; usage at grant: 0 calls / 0 ms.
- Granted: `2026-12-04T14:41:55.852881+00:00`.
- Deadline: `2026-12-04T14:51:55.852881+00:00`.
- State after grant: item remains `Assigned`; lease is active and unreleased.

## Exact CP brief and MADE input

`cp-brief.json` is the exact canonical CP compiler output, preserved as UTF-8
bytes. Its byte count is 1,449. Its SHA-256, CP `bundle_id`, and digest of the
canonical bytes are all
`761abaa0a1bc6cab7747f24ab2565c5f8faee677d23494502a9e566a05bcc533`.

`lease-grant.json` preserves the CP service result. `made-input.json` is the
unchanged exchange envelope used by the prior MADE handoff: a `brief` object
containing `bundle_id`, `byte_count`, and the CP `canonical` string, plus the
exact CP `lease` object. Its SHA-256 is
`04349a0f2427ba88223b6897c09e29a07dbb97a47c3777181e7f7adcdf866f6c`.
Pass this file unchanged to MADE. The full absolute path is:

`C:\Users\wildo\.copilot\repos\copilot-worktrees\Control-Plane\panel-parade-super-barnacle\experiment-artifacts\control-plane-authorised-transaction\made-input.json`

`grant-result.json` records the authority, authorized scope, before/after
state, digests, and CP service result. MADE execution, file modification,
verification, and CP write-back remain pending; this package does not claim the
overall transaction passed.
