# Final lease lifecycle spike evidence

## Scope and reproducibility

Test-only orchestration; no production service, schema, API, or product-path changes. The disposable SQLite database is `lifecycle.db`. Branch: `panel-parade-final-lease-lifecycle-phase`; HEAD: `f33a6308780f7bd025075c3e14ba237b0590f5ec`.

Commands run:

```text
python implementation\spike\final_phase.py prepare --artifacts-dir experiment-artifacts\final-lease-lifecycle-rerun
python -m pytest test-harness/tests/spike/test_final_phase.py -q
python -m pytest test-harness/tests -q
git diff --check
python implementation\spike\final_phase.py complete --artifacts-dir experiment-artifacts\final-lease-lifecycle-rerun --made-stdout experiment-artifacts\final-lease-lifecycle-rerun\made-lease-rerun-2.stdout.json
```

Results: focused tests **5 passed**; full test harness **928 passed**; `git diff --check` passed. MADE invocation arguments, exit codes, stdout, stderr, trace, checkpoint, and integrity records are preserved in this directory. The first MADE process exited 9 at the intentional `--kill-after-request` checkpoint; the resumed process exited 0. See `made-lease-commands-rerun.json` for exact full commands.

## Lease lifecycle

The first durable attempt used lease `lease-seek-observation-duplicate-check-1` in its own DB. Its 15-minute row expired before the delayed MADE receipt arrived; it was marked `expired` through the existing expiry service, not completed. The persisted row has 0 calls / 0 ms. Its late receipt and invocation are retained under `../final-lease-lifecycle/`, including the verified raw stdout SHA-256.

The fresh rerun used the same lease ID in a separate durable DB. CP granted it to `seek` / `seek-observation-duplicate-check` for provider `strata`, budget 6 calls / 3,600,000 ms, at `2026-12-03T21:07:23.949738Z`, deadline `2026-12-03T22:07:23.949738Z`. Before MADE: 0 calls / 0 ms, no outcome. The exact CP canonical brief is 1,141 UTF-8 bytes; SHA-256 and bundle ID are `3938676b056114b1978046411ae49e032cdc19d42b2cb918ae267c79f69dfd55`.

Restart evidence: the prepare harness closed and reopened the same DB before consumption and recompiled the same brief; the completion harness reopened it again and confirmed the same active lease and brief before applying usage. MADE resumed after its deliberate process termination and returned the exact CP lease ID with `consumed: true`, 0 model calls, and 0 ms. CP persisted that usage and released the lease as `completed` at `2026-12-03T21:09:27.980494Z`.

Contention evidence: while the `seek` lease was active, a competing grant returned `LEASE_ACTIVE`. After release, `synthetic-third` acquired the sole slot as `lease-synthetic-third-slot-competition-1` for `synthetic-third-slot-competition`, then was released. The next lease row is also persisted as completed.

## Run A / Run B measurements

The comparison uses the same five seeded items; synthetic-third is excluded. Run A is **17,608 UTF-8 reattachment bytes**. Run B is **6,061 UTF-8 bytes** summed from CP `Brief.byte_count` for those same items.

```text
(17,608 - 6,061) / 17,608 * 100 = 65.58%
SAGE: 12,822 -> 4,035 bytes (68.53%)
SEEK:  4,786 -> 2,026 bytes (57.67%)
```

Run A counts the compact full project-register dump reattached once per seeded increment; Run B sums the compiled brief bytes for each seeded work item. Only `seek-observation-duplicate-check` entered the lease path. The other four were ineligible: two SAGE items were `Claimed Complete`, and the SAGE slot-decision plus SEEK cross-project-observations items had `reasoning_class: small`.

## Limitations

No Strata API key was configured. MADE used `synthetic_no_model_call`, produced no edits, and reported `no_change` with verification false. No live model call, token count, or latency reduction is claimed. Run A's `token_measure` is `estimated` (byte-derived); MADE reports no token fields, so Run B token measurement is unavailable. MADE's `brief_sha256` (`b404a4788ae53f13bbf00746d5f73fc770fcdc52a6531d0c3974e068af9366ca`) is its normalized content digest and is intentionally distinct from the CP canonical-byte bundle ID.
