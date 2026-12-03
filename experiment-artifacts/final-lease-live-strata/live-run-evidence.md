# Live Strata lease receipt

The real provider request completed in 19,045 ms, but its response envelope was rejected (`invalid_response`). MADE reported provider outcome `failed`, no edits, and verification false (`outcome failed`). Exact MADE stdout and invocation records are preserved in this directory; stdout SHA-256 is `b82d3a6b112a8d793ef638f2313605adf620305ba6d9d8afd6a81d40c771d587`.

The receipt for `lease-seek-observation-duplicate-check-1` acknowledged 1 model call and 19,045 ms. CP accrued those values on the same durable row, then released it as `parked` to reflect the failed provider handoff. Persisted row: `used_calls=1`, `used_ms=19045`, `outcome=parked`, `released_at=2026-12-03T21:29:33.200738+00:00`.

Before accrual/release, CP attempted a grant while the lease was active; it was rejected with `LEASE_ACTIVE`. The contention record identifies `synthetic-third` / `synthetic-third-slot-competition`. No post-release grant, rerun, or further provider request was performed.

Machine-readable receipt and before/after rows are in `live-receipt-persistence.json`; the lifecycle JSONL includes the active-slot contention and receipt/release checkpoints.
