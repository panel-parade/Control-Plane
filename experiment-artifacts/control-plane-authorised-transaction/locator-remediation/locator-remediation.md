# Provider locator remediation

## Finding

The locator in the initial `PROVISIONING.md` was copied forward from an obsolete
source revision. Its SHA-256 provenance is recoverable: the value
`6a1958027cee02877425a0d3c3c4e689d38c22c5c493aa0c99dd843e9cb452d1` matches
the 22,069-byte CRLF working-tree form of
`runtime/coding_provider_v1.py` at MADE commit
`cc0814c4be187fb7ca401f387419909d8472b8b7`. That file changed at
`29e6ac0621a615752ebe74c111adf23bb693328d` and was renamed at
`83fdee7af121ea7ee458ddc6baf15027d32e6c30` to
`provider_bridge/coding_provider.py`. The locator path was not migrated.
Therefore this is a stale revision/path, not a lost hash chain.

The old line range 100-109 defined `_relative_path`; its only call site in the
old file was `CodingEditV1.path`. It validated proposed edit paths, not
`evidence_bundle` paths. The similarly numbered helper in
`provider_bridge/coding_provider.py` is also only called for edit paths. It is
not the right evidence locator for the documented evidence-path convention.

## Replacement

The verified replacement is:

`provider_bridge/cp_brief_translator.py#L10-L13@sha256:da191cc981f5dcf0c66d4026c002a69a432b6928c0562d6db040e4f1e70ccbd3`

Those lines explicitly define each `evidence_bundle` path as relative to the
provider workspace, not the Control Plane repository. The file was read from
the clean actual MADE worktree at
`C:\Users\wildo\.copilot\repos\copilot-worktrees\MADE-runtime\panel-parade-automatic-adventure`,
branch `panel-parade-authorized-provider-transaction`, HEAD
`5fee97c1c876b3144b49fd89f6f7520318c9ea7b`. The path resolved inside that
workspace and the exact checkout bytes were read without writing to MADE.

The checkout has `core.autocrlf=true`; its 13,588-byte CRLF file has SHA-256
`da191cc981f5dcf0c66d4026c002a69a432b6928c0562d6db040e4f1e70ccbd3`. The
Git blob is 13,256 bytes with SHA-256
`980a0ec007b99bcda438619946e2897d8aa4364e2a405929cc2580e10c209448`; applying
the configured CRLF checkout conversion reproduces the exact bytes read from
the provider worktree.

## Source chain and register status

The old value appears in the original `PROVISIONING.md`, then verbatim in
`retry-04/t1-evidence.json` and `retry-04b/retry5-t1-evidence.json`. The T1
records identify `PROVISIONING.md` as the source. The live register has that
single distinct evidence value on retry-04 (audit 14) and retry-5 (audit 16);
the initial item and retries 1-3 have no evidence refs. This was an explicit
literal value passed through T1, not a digest or path inferred by the compiler.

The corrected value was not written to the live register. There is no
`Assigned` `made-runtime` item left for a valid T1, retry-04 is already
`Active`, and retry-5 is `Blocked`. T1, T4 and T7 are the only transitions
that append refs; T4 would falsely claim work completion, and creating a fresh
item would be retry-6, which is not authorized. The replacement is recorded
for the next authorized T1 registration; no retry-6 registration or grant, no
provider contact, and no MADE workspace write occurred in this investigation.

## Reproduction

The exact replacement hash command and both identical outputs, plus the
historical hash reconstruction, are recorded in `hash-reproduction.json`.
`registry-inventory.json` and `provider-worktree-verification.json` preserve
the read-only inputs and findings.
