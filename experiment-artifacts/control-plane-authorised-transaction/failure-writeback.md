# MADE failure write-back

The MADE session made one real Strata invocation for lease
`lease-made-runtime-cp-authorized-doc-path-1`. The provider returned
`provider_unavailable` with `ConnectError: All connection attempts failed`.
No file was edited, the target digest remained
`6820e2a878679ae7c19760a26c6751b7df5f2bd8e82007f0878f76b275bca8bb`, and
verification was `not_run`. The committed MADE execution evidence measures
2,426 ms; the handback itself reports one call but no duration.

Control Plane recorded the actual usage as 1 call and 2,426 ms. It recorded the
work item through its existing `Assigned → Active → Blocked` transitions, with
the provider-unavailable reason, and added no evidence references. It did not
mark the item complete or verified.

CP then attempted the handback's exact lease outcome, `failed`. The API rejected
it with `ValueError: unknown lease outcome: 'failed'`. The supported lease
outcomes are `completed`, `parked`, `over_budget`, and `expired`; the failure
was not mapped to any of them. The lease therefore remains active with
`released_at=null` and `outcome=null`; lease closure was not achieved.

The CP transaction identifier is the lease ID, while MADE's handback
`transaction_id` is the work ID. The handback was correlated to the CP record
using the matching lease, project, and work IDs. Exact handback, MADE-side
evidence, before/after registry snapshots, and structured transition/rejection
details are retained alongside this report.
