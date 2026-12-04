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

- Coding-provider authority is for experimental use only.
- FIC26-011 is deferred as “Proposed / needs separate review”.
- No token-accounting work is authorised; it is deferred to a future observability task.
- The protected runtime seal follows Option C: quarantine the experimental work and re-implement later outside the sealed namespace.
- Evidence durability is provided by `experiment-artifacts/made-runtime-spike-evidence/`.

## Open governance items

G2, G5, G6, and G8 remain open. This closure record does not resolve or reinterpret them.

## Authority boundary

No further implementation, provider call, or protected-runtime-seal change is authorised
under this spike. Any follow-on requires separate authorization and governance review.
