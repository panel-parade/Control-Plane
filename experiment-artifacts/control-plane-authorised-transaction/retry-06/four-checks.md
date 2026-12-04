# Retry-6 pre-grant registration and verification

At this checkpoint the four checks were reported before any lease grant or
provider dispatch.
- **Work item:** `made-runtime-cp-authorized-doc-path-retry-6` (`Active`), no lease granted and no provider contact.
- **T1 audit:** audit ID `19`, evidence ref sequence `1`; `evidence_refs` contains the exact approved locator.
- **Brief:** bundle `4978267dad41b70f581b90ac847e9d42a910b918b01e9b1e938a9a841b41c09c`, `1938` canonical UTF-8 bytes; `evidence_gap: false`, one evidence bundle entry. Exact canonical payload: `cp-brief.json`.
- **Provider workspace:** actual checkout at MADE HEAD `5fee97c1c876b3144b49fd89f6f7520318c9ea7b` resolves `provider_bridge\cp_brief_translator.py`; `13588` bytes, SHA-256 `da191cc981f5dcf0c66d4026c002a69a432b6928c0562d6db040e4f1e70ccbd3`.
- **Digest reproduction:** two identical invocations of the command in `four-checks.json` returned the same byte count and hash.

## Authorized lease grant

After the four checks were accepted, the lease was granted through
`ReasoningLeases.grant`: `lease-made-runtime-cp-authorized-doc-path-retry-6-1`,
6 calls / 1,200,000 ms, granted at `2026-12-04T19:20:52.172003+00:00`,
deadline `2026-12-04T19:40:52.172003+00:00`. The wall-clock budget is a
Control Plane scheduling parameter, not a Contract v1 constant. Provider
request timeout is explicitly configured at 120,000 ms, separate from the
60,000-ms default. The exact lease-wrapped payload is `made-input.json`.
No provider request was made and no MADE handoff was sent.

## MADE execution and Control Plane write-back

MADE's exact handback was `completion_status: completed`,
`verification_outcome: true`, one used call, and resulting target digest
`3636288119b7dcf7f97b8f846d216db72e251f55b91eb6330d4060b1cd64d229`. Its
execution evidence records one generated provider invocation, HTTP 200,
18,901 ms elapsed, explicit 120,000-ms timeout, and a passing verification
command (exit 0). All 12 MADE source manifest entries were verified against
commit `4dc8b2665b289c404eb19884f13a07b82de7be2a`.

CP accrued 1 call / 18,901 ms, then followed T4 (`Active` to `Claimed
Complete`, audit 20) and T5 (`Claimed Complete` to `Complete`, audit 21).
Lease `lease-made-runtime-cp-authorized-doc-path-retry-6-1` was explicitly
released with outcome `completed` at `2026-12-04T19:26:09.851598+00:00`;
final usage is 1 call / 18,901 ms. The work item is `Complete`, the project
usage totals are 4 calls / 52,219 ms, and no active lease remains. No retry-7
was created and CP made no provider request or MADE workspace write.
