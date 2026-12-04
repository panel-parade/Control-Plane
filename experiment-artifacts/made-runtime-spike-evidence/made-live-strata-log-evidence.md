# Live Strata log evidence

- CP brief: 1,141 UTF-8 bytes; verified SHA-256 `4b1dc5a8282e4223952c786ed756b4188baa4139a328354e72b396a6e9f3f5ee`.
- Live provider window: `2026-12-03T21:28:03.464019Z` to `2026-12-03T21:28:22.859359Z`; one provider call was attempted. The initial kill-after-request CLI invocation exited 9 before calling the provider.
- MADE recorded `provider_elapsed_ms=19045`; outcome `failed`, error `invalid_response`; no edits were applied.
- Verification is unverified because the provider outcome was failed: `verified=false`, detail `outcome failed`. The brief's verification command did not run, so this is not a harness test failure.
- The raw provider response body was not retained. The temporary driver work directory, which held the raw envelope/request files, was removed after extracting sanitized evidence. The adapter report contains only the error code and usage receipt.

## Strata server log

The shared log was read without copying its full contents. Baseline snapshot at `2026-12-03T21:27:35.4538968Z`: 7,550 lines, 1,015,479 bytes, 1,191 aggregate prompt records. After snapshot at `2026-12-03T21:29:43.6155954Z`: 7,572 lines, 1,018,113 bytes, 1,195 aggregate prompt records. There were 22 appended lines, including four aggregate prompt records. The log's last-write time was `2026-12-03T21:29:10.4557631Z`.

The four records below are the exact aggregate lines appended after the baseline byte offset. None contains a per-record timestamp. The broad baseline-to-after interval includes time before and after the provider window, and this server also serves the Strata desktop app.

| Log line | Prompt tokens N | Reused | Read | Prefill ms | Generated tokens | Generate ms | Sum ms | Difference from MADE 19,045 ms |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 7552 | 803 | 0 | 803 | 884 | 1,536 | 14,220 | 15,104 | -3,941 |
| 7557 | 2,357 | 2,338 | 19 | 165 | 494 | 3,531 | 3,696 | -15,349 |
| 7562 | 98,471 | 0 | 98,471 | 23,521 | 1,168 | 11,332 | 34,853 | +15,808 |
| 7568 | 99,957 | 98,440 | 1,517 | 1,446 | 212 | 2,099 | 3,545 | -15,500 |

No token record is attributed to the spike request: without per-record timestamps, the four records cannot be placed inside the 19.395-second live-call interval. The closest sum is 15,104 ms, 3,941 ms shorter than MADE's 19,045 ms; that is not sufficient to identify it as the spike call. The other three sums also do not match. Therefore the spike's actual prompt/reuse/read/generated token counts and a live-token comparison with Run A are unavailable; no counts are inferred from bytes.

For byte context only, the exact live CP brief was 1,141 bytes. The earlier CP-confirmed Run A five-item register reattachment was 17,608 bytes; byte comparisons do not establish token counts.

## Evidence files

All files are in `C:\Users\wildo\.copilot\session-state\248650b8-54a0-448b-b218-1347d203b236\files`. SHA-256 values are recorded in `made-live-strata-evidence-manifest.json`.
