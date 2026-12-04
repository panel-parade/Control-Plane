# Milestone 2 shared-slot evidence

The Project Registry contains separate active identities: `seek` maps to
`/home/wildo/projects/SEEK`, and `sage` maps to `/home/wildo/projects/SAGE`.
Registry snapshots before and after registration are included. Each project
has exactly one demonstration work item, one lease, its own T1 evidence and a
separate audit chain.

## Sequential transactions

| Project | Work item | Lease | Bundle | Result |
|---|---|---|---|---|
| SEEK | `seek-shared-slot-demo-01` | `lease-seek-shared-slot-demo-01-1` | `fb4347d6a29baa2afb0e663a859975845db9a14a2aed7a83da7bfdf29ce91e8c` | Complete; 1 call / 18,045 ms |
| SAGE | `sage-shared-slot-demo-01` | `lease-sage-shared-slot-demo-01-1` | `6206e1f45599bdb70533e60e3e70183ac62590f3342b5d1d1c98ee723043ebe3` | Complete; 1 call / 13,844 ms |

Both transactions used the same `strata` endpoint
`http://127.0.0.1:47831/v1` and 120,000-ms provider timeout. SEEK's lease
closed at `2026-12-04T19:55:02.720419+00:00`; SAGE's lease was granted later,
at `2026-12-04T19:57:08.283793+00:00`. There was no overlap or concurrency.
The combined measured provider elapsed time was 31,889 ms across two calls.

Each project's README evidence locator was hashed from that project's actual
workspace, reproduced twice and persisted through T1. Both compiled briefs
had non-empty evidence bundles and `evidence_gap: false`. Audit IDs 22-25
belong to SEEK; 26-29 belong to SAGE.

## Workspace results

- SEEK created `docs/shared-slot-seek.txt`: 106 LF-only bytes,
  SHA-256 `313533a1b7f5329b0ebed3bbacfb49b201a26136154b55b9e3a174617b7ccb7a`.
- SAGE created `docs/shared-slot-sage.txt`: 109 bytes,
  SHA-256 `9dfb4469096dab9bb224cb2fc18e6ba4f75e76c8ea928c29ad150015909dc800`.
- Both files remain untracked in their respective workspaces; SEEK HEAD
  remains `f236a3c615717683a84f292dbae1264541265b7d`, and SAGE HEAD remains
  `567b9d1a737c9db14fe18bf622211d9e91f2ec75`.
- Both items reached `Complete`; both leases were explicitly released as
  `completed`; project usage is 1 call / 18,045 ms for SEEK and 1 call /
  13,844 ms for SAGE. No active lease remains.

MADE's SAGE execution bundle is commit
`e5b47ac731c09adf27ec2ba652ab9c417dfcc8b1`; the corrected 12-entry manifest
is commit `dba93937b86d9aceb0c0d5c7786777f2dae756d1`. All entries were
verified against committed Git blobs and copied under `sage/made-evidence/`.
One local pre-provider guard stopped before any provider invocation; it was
corrected, and exactly one provider call occurred for SAGE. The source
execution evidence confirms 13,844 ms elapsed and verification exit 0.

The compact machine-readable transaction comparison is
`sequence-summary.json`. Per-project check records, payloads, leases, audit
chains, before/after registry snapshots and provider evidence accompany this
report.
