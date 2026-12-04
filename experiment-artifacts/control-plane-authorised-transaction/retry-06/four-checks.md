# Retry-6 registration and verification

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
