# Retry-5 write-back

**Result: BLOCKED downstream by an absent CP-supplied evidence locator; the provider itself returned a generated edit.**

- MADE verified the exact 1,847-byte CP brief, confirmed `iq3_xxs` readiness, and made one Strata invocation at `http://127.0.0.1:47831/v1` with the explicit 120,000-ms timeout. Provider returned HTTP 200, outcome `generated`; measured provider elapsed time was 17,100 ms.
- The edit was not applied: MADE could not find `runtime/coding_provider_v1.py` in the provider workspace to verify the declared SHA-256, so the proposed edit was not evidence-justified. The verification command failed with exit 1 (`AssertionError`); target digest remained unchanged. This is not characterized as a provider failure.
- CP accrued 1 call / 17,100 ms, transitioned the work item Active to Blocked with the exact locator failure reason, and explicitly released the lease as `blocked` at `2026-12-04T17:40:25.324746+00:00`.
- Final lease: `lease-made-runtime-cp-authorized-doc-path-retry-5-1`, outcome `blocked`, 1 call / 17,100 ms. Registry item state: `Blocked`.
- Locator inspection: the exact MADE retry-5 commit lacks `runtime/coding_provider_v1.py`; commit `83fdee7a` renamed it to `provider_bridge/coding_provider.py`. The old digest is now traced to the CRLF working-tree bytes at historical commit `cc0814c4` and predates the later file change and move. The path should have been migrated; the hash provenance was recoverable, not lost. See `provider-locator-provenance.json`.
- No retry-6 was created and CP made no provider request.

Copied MADE evidence and its source manifest are in `made-evidence/`; all 10 source manifest entries were verified against committed Git blobs. See `writeback-result.json` and the registry before/after snapshots.
