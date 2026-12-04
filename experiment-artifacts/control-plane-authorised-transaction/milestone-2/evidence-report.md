# Milestone 2 shared-slot evidence

The Project Registry contains separate active identities: `seek` maps to
`/home/wildo/projects/SEEK`, and `sage` maps to `/home/wildo/projects/SAGE`.
Before/after registration snapshots are recorded at the milestone root.

## SEEK

Work item `seek-shared-slot-demo-01` used its own T1 evidence and audit chain.
Its README evidence locator was resolved and hashed from the actual SEEK WSL
workspace; the four pre-grant checks passed. The item received lease
`lease-seek-shared-slot-demo-01-1` for 6 calls / 1,200,000 ms on the shared
`strata` endpoint, with a separately configured 120,000-ms provider timeout.

MADE performed one provider invocation and created
`docs/shared-slot-seek.txt` in the SEEK workspace. The exact verification
passed; the target is 106 LF-only bytes with SHA-256
`313533a1b7f5329b0ebed3bbacfb49b201a26136154b55b9e3a174617b7ccb7a`. The
file remains an untracked working-tree change in SEEK. CP accrued 1 call /
18,045 ms, transitioned the item to `Complete`, and explicitly released the
lease as `completed`; there is no active lease. All 11 entries from MADE's
committed source manifest were verified and copied under `seek/made-evidence/`.

## Next gate

The SAGE project identity is registered, but no SAGE work item or lease has
been created. Continue only after the coordinator authorizes the SAGE
transaction; the two executions must remain sequential.
