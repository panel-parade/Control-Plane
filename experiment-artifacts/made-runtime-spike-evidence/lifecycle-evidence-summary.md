# MADE final lease lifecycle evidence

- Branch: `panel-parade-lease-lifecycle-spike`
- HEAD: `7cfde6034e1fc341d94d266a6a13beccf8020faf` (no commit created)
- Prior durable row: the old `final-lease-lifecycle` lease was marked `expired` (not completed) and was not reused. The fresh durable row is in `final-lease-lifecycle-rerun/lifecycle.db`; its exact request artifact is `final-lease-lifecycle-rerun/lease-request.json`.
- Fresh CP brief: 1,141 UTF-8 bytes, SHA-256 `3938676b056114b1978046411ae49e032cdc19d42b2cb918ae267c79f69dfd55`.
- Lease: `lease-seek-observation-duplicate-check-1` for `seek/seek-observation-duplicate-check`, provider `strata`, budget 6 calls / 3,600,000 ms; grant `2026-12-03T21:07:23.949738Z`, deadline `2026-12-03T22:07:23.949738Z`.
- Restart: first process exited 9 after request start; resumed process exited 0. The final JSON stdout records the same supplied lease ID through grant, request, usage receipt and hand-back.
- Brief digests have distinct definitions: `brief_bundle_id` (`3938676b056114b1978046411ae49e032cdc19d42b2cb918ae267c79f69dfd55`) is the SHA-256 of the exact 1,141-byte CP canonical JSON, verified against the request artifact. `brief_sha256` in MADE stdout (`b404a4788ae53f13bbf00746d5f73fc770fcdc52a6531d0c3974e068af9366ca`) is `CpBriefV1.content_sha256()` over MADE's normalized brief mapping after dropping `generated_at`; loading also normalizes `schema` to `schema_version`, converts `evidence_gap` from bool to lowercase text, and serializes observation objects as compact JSON strings. Thus the hashes are not expected to match; the CP canonical digest is preserved separately as `brief_bundle_id`.
- Usage receipt: `model_calls=0`, `wall_clock_ms=0`; synthetic no-change only, with no live model call, tokens, edits, or verification.
- Contention: while `seek` held the lease, `synthetic-third` was blocked with `LEASE_ACTIVE`; after hand-back it acquired `synthetic-third-slot-competition` and was released.
- Run A vs Run B byte comparison (CP-confirmed, same five seeded items): 17,608 to 6,061 bytes, saving 11,547 bytes (65.58%). Per project: SAGE 12,822 to 4,035; SEEK 4,786 to 2,026. This is byte size only; no token or latency savings are claimed.
- Focused validation: `python -m pytest tools/spike/tests/test_spike_driver.py -q` exited 0 (13 tests); raw output is saved in `focused-tests-rerun.stdout.bin`. `git diff --check` passed.
- Actual CLI invocations and exit codes are in `made-lease-commands-rerun.json`; `made-lease-rerun-2.stdout.json` is the unmodified stdout bytes (SHA-256 `973b670d548b681283f6a91bf06dc3ce95073d9d61e3ebb0cca472ab5555fc21`). The brief itself, provider prompt and response content were not retained.
- CP persistence was verified in the fresh durable `reasoning_leases` row: `used_calls=0`, `used_ms=0`, outcome `completed`, released at `2026-12-03T21:09:27.980494Z`. The post-receipt row snapshot is in `durable-lease-row-rerun-after-receipt.json`.
