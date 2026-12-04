# Retry 02 result

**Classification: BLOCKED BEFORE PROVIDER INVOCATION — CP/MADE BRIEF
TRANSLATION INCOMPATIBILITY.** The CP grant, authorized handoff, and CP
write-back are proven. No provider endpoint probe, provider invocation, file
edit, or verification occurred.

MADE verified the exact committed CP payload byte-for-byte: 2,179 bytes,
SHA-256 `6beb5d6114fa48d601748c773b0496c93e5c61dd5150b3cde7f73bf65db4ae27`.
The 1,501-byte canonical brief has bundle ID/SHA-256
`f39188e43dfbec0bea419ad1e3b1dd2389f59e0aa5d1f4e4c940a519be65d8f3`.
MADE's existing `translate_cp_brief()` rejected the CP `open_exceptions` object
entry with the exact error `BriefError: open_exceptions entry must be a
string`. The CP compiler emitted
`[{"age_min":0,"kind":"LONG_TERM_BLOCK"}]`; the translator expects strings.
MADE did not normalize this entry or proceed to endpoint readiness. The target
digest remained
`6820e2a878679ae7c19760a26c6751b7df5f2bd8e82007f0878f76b275bca8bb`.

The earlier-brief history needs a precise qualification. The original
transaction's `cp-brief.json` had `open_exceptions: []`. Retry-01's committed
CP brief and MADE input did contain the object entry above, but retry-01's
MADE evidence records a readiness preflight failure and no translator error.
Therefore retry-02 is the first committed attempt where MADE is documented
rejecting the CP-rendered object; it is not accurate to say retry-01's payload
had no `open_exceptions` entry.

CP applied the handback at `2026-12-04T16:54:02.345048+00:00`, before the lease
deadline `2026-12-04T17:01:08.281087+00:00`. It accrued 0 calls / 0 ms and
recorded the exact translator blocker through `Assigned → Active → Blocked`.
The exact handback lease outcome `blocked` was rejected with
`ValueError: unknown lease outcome: 'blocked'`; no mapping was made. The lease
remains active and unreleased with null outcome and zero usage. No completion
or verification is claimed.

The retry-02 provider base URL recorded in the CP transaction evidence is the
Intent Owner-supplied corrected endpoint `http://127.0.0.1:47831/v1`. It was
not probed during this attempt because translation failed first. MADE's
coordinator-reported readiness probe is preserved as reported context, not as
a retry-02 observation.

Evidence: `made-evidence/brief-translation-error.txt`,
`made-evidence/execution-evidence.json`, `made-evidence/made-handback.json`,
`made-evidence/made-input.json`, `writeback-result.json`,
`registry-before-writeback.db`, and `registry-after-writeback.db`. MADE files
are exported copies from commit `0b46d9a964aabcfda9fa42f7a8ed0f2d373332dd`.
