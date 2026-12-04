# One Slot, Two Projects spike closure

**Status: CLOSED — complete, no branches merged, no pull requests opened.**

This closure record is administrative documentation. It does not amend ADR-006: its §1
contract remains frozen and its status remains `Accepted — FROZEN`.

## Retained experimental branches

- Control-Plane: `panel-parade-one-slot-two-projects-spike`
- Control-Plane: `panel-parade-final-lease-lifecycle-phase`
- MADE-runtime: `panel-parade-one-slot-two-projects-spike`
- MADE-runtime: `panel-parade-lease-lifecycle-spike`

These branches are retained as experimental evidence; none is merged.

## Evidence sets

The four retained evidence sets are:

- `experiment-artifacts/final-lease-lifecycle/` — initial attempt and expiry evidence.
- `experiment-artifacts/final-lease-lifecycle-rerun/` — completed synthetic lifecycle rerun and Run A/Run B byte measurements.
- `experiment-artifacts/final-lease-live-strata/` — live provider attempt, receipt, persisted usage, and failed-response evidence.
- `experiment-artifacts/made-runtime-spike-evidence/` — exported copies of MADE-side spike evidence, with README and hash manifest.

The Programme Office decision package is `spike-decision-package-2026-12-04.md`.
The earlier evidence reports are `experiment-artifacts/final-lease-lifecycle-rerun/evidence-report.md`
and `experiment-artifacts/final-lease-live-strata/live-run-evidence.md`.

## Applied governance rulings

- FIC26-011 is deferred as “Proposed / needs separate review”.
- No token-accounting work is authorised; it is deferred to a future observability task.
- The protected runtime seal follows Option C: quarantine the experimental work and re-implement later outside the sealed namespace.
- Evidence durability is provided by `experiment-artifacts/made-runtime-spike-evidence/`.

## Governance decisions (2026-12-04)

- **G2 — ADR-006 §9/§10 scope breach: ratified retrospectively.** The breach produced valid evidence, and this closure record documents it. ADR-006 remains unamended and its status stays `Accepted — FROZEN`.
- **G5 — `parked` as a lease outcome: ratified.** The spike demonstrated a genuine use case: a lease consumed by a provider call whose output failed the contract.
- **G6 — byte-reduction evidence: accepted as valid scheduling evidence only.** It is not token or cost evidence.
- **G8 — runtime seal violation (numbered G4 in the merge-readiness package): keep experimental and defer.** With no merge there is no immediate risk; Option C quarantine stands.
- **Coding-provider authority: approved for experimental use only, not production.**

Every governance item raised by this spike (G1–G9) is now closed.

## Authority boundary

No further implementation, provider call, or protected-runtime-seal change is authorised
under this spike. Any follow-on requires separate authorization and governance review.
