# Retry 01 result

**Classification: BLOCKED BEFORE PROVIDER INVOCATION.** CP's fresh grant, exact
authorized handoff, and CP write-back are proven. No provider edit or
verification occurred; lease closure was rejected.

MADE verified the exact CP payload byte-for-byte (payload SHA-256
`df088cd74b9800ccb4c1aba5f4f368faad1c1cf593896b7420e35f865728170d`;
canonical brief bundle ID and SHA-256
`4bb4f1580b4917026ba4fae46622920926ac6821872dd07086c8fb3b099efa24`;
1,501 bytes). Its single preflight GET to
`http://127.0.0.1:18500/v1/models` returned HTTP 401
`authentication_error: missing or wrong API key`; GET `/api/ps` returned HTTP
404 `not found`. The loopback server was reachable, but provider authentication
failed and loaded-model readiness could not be confirmed. There were zero
provider invocations and verification was `not_run`. The Intent Owner had
reported that `IQ3_XXS` was restored; this readiness preflight did not confirm
it.

CP applied the handback at `2026-12-04T16:46:21.723234+00:00`, before the lease
deadline `2026-12-04T16:50:45.339175+00:00`. It accrued 0 calls / 0 ms and
recorded the real authentication/readiness blocker through `Assigned → Active
→ Blocked`; it did not alter the previous transaction or claim completion.
The exact handback lease outcome `blocked` was rejected with
`ValueError: unknown lease outcome: 'blocked'`. No outcome mapping was made;
the fresh lease remains active and unreleased with null outcome and zero usage.
The target digest remains
`6820e2a878679ae7c19760a26c6751b7df5f2bd8e82007f0878f76b275bca8bb`.

Evidence: `made-evidence/readiness-blocker.json`,
`made-evidence/made-handback.json`, `made-evidence/made-input.json`,
`writeback-result.json`, `registry-before-writeback.db`, and
`registry-after-writeback.db`. MADE artifacts are exported copies from commit
`91207806a69050b8d91ac1620447a6f26ad36059`.
