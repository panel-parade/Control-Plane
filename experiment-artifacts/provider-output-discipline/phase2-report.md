# Provider Output Discipline — Phase 2 report

`generated` + `verified` for the first time with retained, reproducible evidence.

## 1. Result

Two consecutive spike-driver runs, driven through the real path
`CpBriefV1 → LeaseGate/QueueManager → CodingRequestV1 → render_coding_prompt_v1 → StrataCodingProviderV1 → CodingEnvelopeV1 → apply_coding_edits → run_verification`, both produced:

| field | run 1 (`work/phase2`) | run 2 (`work/phase2b`) |
| --- | --- | --- |
| `provider_outcome` | `generated` | `generated` |
| `provider_error_code` | `null` | `null` |
| `edits_applied` | `["widget_report.py"]` | `["widget_report.py"]` |
| `edits_rejected` | `[]` | `[]` |
| `verification.verified` | `true` (returncode 0) | `true` (returncode 0) |
| `provider_elapsed_ms` | 11,085 | 13,035 |
| driver exit code | 0 | 0 |
| lease / queue | `completed` / `succeeded` | `completed` / `succeeded` |

`invalid_response` did not occur in either run.

## 2. The brief used

`phase2-brief.json` — canonical `cp-brief-v1`, 1,506 chars,
`content_sha256 5e906e5a23db01ef4541a69929a9dea18de564fafe83f1f71f45b755217a32da` (excludes `generated_at`).

- `intent`: add a workspace module `widget_report.py` reporting the spike target widget label.
- `done_criterion`: `python -c "import widget_report; print(widget_report.describe())"` prints `widget:panel-parade` — satisfiable **only** by creating a file.
- `evidence_bundle` (real, existing, workspace-relative): `spike_target.py` lines 1–12 — "Defines `WIDGET_LABEL = \"panel-parade\"` and `label()`".
- `evidence_gap`: `""` (the field is a string with `allow_empty=True`; empty means no gap — this is what "false" maps to in this schema).
- `relevant_observations`: `spike_target.py` has no `describe()`; `widget_report.py` is absent so the verification command currently fails with `ModuleNotFoundError`; the verification command runs with the workspace root as import root.
- `verification.command`: `python -c "import widget_report; print(widget_report.describe())"`, `expected: widget:panel-parade` — **workspace-relative**, which is the fix for the original brief's Control-Plane-relative command that could never verify.
- `budget`: 2 model calls, 120,000 ms wall clock.

Brief design decision: the done-criterion is satisfied by a **new file** (`line_start 1, line_end 0`) rather than an edit to `spike_target.py`. `apply_coding_edits` treats `line_end = 0` as "new file"; for an existing file that region math duplicates the whole file, so a new-file brief avoids both that trap and byte-level guessing of an existing region. Fixture area used: `tools/spike/fixtures/workspace/` (disposable, already the spike fixture workspace) — no production source touched.

## 3. Provider response body

Recorded envelope the spike persisted (`tools/spike/work/phase2/envelopes/req-panel-parade-phase2-verified-edit.json`, copied into `phase2-target-after.json`):

```json
{"schema_version":"coding_envelope_v1","envelope_id":"env-panel-parade-phase2-verified-edit",
 "request_id":"req-panel-parade-phase2-verified-edit","project_id":"panel-parade",
 "work_id":"phase2-verified-edit","provider_id":"strata","model":"qwen3.8-flash-next-iq3_xxs",
 "outcome":"generated","error_code":null,"authoritative":false,
 "summary":"Created widget_report.py so the verification command can import it and print widget:panel-parade using spike_target.WIDGET_LABEL.",
 "edits":[{"path":"widget_report.py","line_start":1,"line_end":0,
   "content":"import spike_target\n\n\ndef describe():\n    return f\"widget:{spike_target.WIDGET_LABEL}\"\n",
   "why":"The brief evidence shows spike_target.py defines WIDGET_LABEL = \"panel-parade\", and the verification command requires widget_report.describe() to print widget:panel-parade."}]}
```

Because the adapter discards the raw wire body, `phase2_capture.py` replayed the **byte-identical saved coding request** (1,940 chars, `brief_sha256 e6c1fafd…` = the request's brief hash) through the real `StrataCodingProviderV1.invoke()` with a recording transport (`phase2-provider-response.json`):

- request: `POST http://127.0.0.1:18500/v1/chat/completions`, payload keys `max_tokens, messages, model, stream, temperature` (4,302 B), `max_tokens 2048`, `temperature 0.0`, headers `authorization, content-type`; **no tools, no `response_format`**. System prompt 460 chars, user prompt 3,368 chars. Bearer key taken from the Strata instance config in-process only — never printed or stored.
- response: HTTP 200, 8,388 wire bytes, `finish_reason "stop"`, `message` keys `content, reasoning_content, role`; `content` = 755 chars of strict JSON (no code fence), `reasoning_content` = 6,609 chars; `usage = {prompt_tokens 989, completion_tokens 1733, total_tokens 2722, reasoning_tokens 1553}`.
- wire content verbatim:

```json
{"schema_version":"coding_envelope_v1","envelope_id":"lease-panel-parade-phase2-verified-edit","request_id":"req-panel-parade-phase2-verified-edit","project_id":"panel-parade","work_id":"phase2-verified-edit","provider_id":"strata","model":"qwen3.6-plus","outcome":"generated","summary":"Created widget_report.py so describe() returns widget:panel-parade using spike_target.WIDGET_LABEL.","error_code":null,"edits":[{"path":"widget_report.py","line_start":1,"line_end":0,"content":"import spike_target\n\ndef describe():\n    return \"widget:\" + spike_target.WIDGET_LABEL\n","why":"The brief evidence shows spike_target.py defines WIDGET_LABEL = \"panel-parade\" and the verification command requires a top-level widget_report module with describe()."}]}
```

- replay envelope: `outcome generated`, 1 edit, `matches_request() true`. Not byte-equal to the spike's envelope — `diff_keys: [edits, envelope_id, model, summary]` (surface variation: f-string vs concatenation, wording, `envelope_id`). Reproducible in shape across three calls (`temperature 0.0` is not bit-deterministic under reasoning sampling).
- Notable provider-discipline facts: the model echoed the **lease id** as `envelope_id` (the adapter only substitutes its `env-<request_id>` fallback when the provider supplies none) and claimed a hallucinated `"model":"qwen3.6-plus"` (the adapter overwrites `model` with the configured id — `helper_adapter_strata_v1.py` envelope rebuild, ~L265-278).

## 4. Validator verdict

`CodingEnvelopeV1` accepted the envelope in all three cases (`from_json` succeeded, `__post_init__` guards passed, `matches_request() true`, `outcome generated` with 1 edit and `error_code null`).

The guard that fired in the original failure — `runtime/coding_provider_v1.py` L294-295, `if self.error_code is not None and self.error_code not in CODING_ERROR_CODES: raise CodingError("error_code must be a known coding error code")`, mapped to adapter error `invalid_response` (`helper_adapter_strata_v1.py` ~L255-257) — did **not** fire: `error_code` is `null`, which the Phase 1 prompt now explicitly permits for `no_change`/`generated`. Validation was not weakened: no enum member, guard, or budget changed in Phase 2 (zero source edits).

## 5. Edit applied — before / after

Before (`phase2-target-before.json`): workspace held only `spike_target.py`, 12 lines, sha256 `fad203dc2055fbbe201b6b913e644aa814d51c5c0c8ad9e4baeba0f11e483bd0`. `widget_report.py` absent.

After run 1 (`phase2-target-after.json`): `widget_report.py` created by the provider, 5 lines, sha256 `030725e2bc363642fc58fb08c76e57d82c735913856c0b277bfe26f9f7dbf8f8`:

```python
import spike_target


def describe():
    return f"widget:{spike_target.WIDGET_LABEL}"
```

`spike_target.py` unchanged (`fad203dc…`). After run 2 the authored file was a stylistic variant, sha256 `553266f249519d6839c5a20a99b61f96fe972f497c6f0c04263aa03ffc7fafc8` (`return "widget:" + spike_target.WIDGET_LABEL`).

## 6. Verification command and output

Run inside the provider workspace by the driver (`run_verification`, cwd = `tools/spike/fixtures/workspace`, 120 s ceiling):

```
python -c "import widget_report; print(widget_report.describe())"
expected: widget:panel-parade
output:   widget:panel-parade
returncode: 0     verified: true
```

Standalone re-check of the same command in the same cwd: stdout `widget:panel-parade`, exit 0 (`phase2-verification-output.txt`).

## 7. Outcome and durable journal

Both runs recorded all 7 journal events (`spike.brief.loaded → lease.granted → request.started → envelope.recorded → edits.applied → verification → handed_back`) in the hash-chained `made_v7_history` table; full payloads and `record_hash` values are in `phase2-journal.json`. Lease `lease-panel-parade-phase2-verified-edit` ended `completed`, queue `succeeded`, `keep_alive_seconds 120`, `resumed false`.

## 8. Files touched / repo state

No repository source change was made in Phase 2. The only repository mutation was the provider-authored fixture file plus `__pycache__`, both removed afterwards: `tools/spike/fixtures/workspace/` is back to `spike_target.py` only and `git status --porcelain` is clean. `tools/spike/work/phase2*/` (gitignored scratch: state DB, saved coding request, recorded envelope) is left in place so the evidence is re-inspectable.

No commit was made in Phase 2 (its required-evidence list contains no commit requirement) — say the word if you want the brief/journal captured durably in the repo. Nothing was pushed, no PR opened, nothing merged, no branch merged. Phase 1 commit `29e6ac0621a615752ebe74c111adf23bb693328d` remains HEAD of `panel-parade-strata-invalid-response-diagnosis`; the original failure evidence and Phase 1 artefacts are untouched.

Focused tests: `tests/runtime/test_coding_provider_v1.py tests/runtime/test_helper_adapter_strata_v1.py tools/spike/tests` → 36 tests, exit 0. `tools/phase9/tests` → 152 tests, 151 pass, 1 fail: `test_phase9_change_set_keeps_the_protected_runtime_sealed`, the pre-existing blocker from `cc0814c4` with an unchanged 6-path violation list (`runtime/coding_provider_v1.py`, `cp_brief_v1.py`, `helper_adapter_registry_v1.py`, `helper_adapter_strata_v1.py`, `helper_adapter_v1.py`, `provider_lease_v1.py`) — Phase 2 added nothing to that list.

## 9. Is this the first verified provider edit in the programme?

Yes for **retained, reproducible** evidence: this is the first time a coding provider's `generated` envelope with a real edit was applied and verified in-workspace with surviving artefacts (hash-chained journal, saved coding request, recorded envelope, before/after file hashes) — demonstrated twice from a pristine fixture workspace.

Provenance caveat: `tools/spike/README.md` claims an earlier live-Strata spike run applied one edit and verified `widget:panel-parade` at exit 0, but that account states "no raw response payloads were retained" and predates the committed `invalid_response` failure evidence (closed-spike evidence shows exit 2, `outcome parked`). The earlier claim is therefore not reproducible and is not counted here.

## 10. Residual gaps

1. **Not end-to-end.** The spike's lease/approval is local and self-granted (`--approve-edits`, in-process approver). A real provider edit would still need a genuine Control Plane lease grant and CP writeback/handback to count as end-to-end.
2. **Provider telemetry is discarded.** `helper_adapter_strata_v1.py` keeps only `choices[0].message.content` and drops `usage` and the raw wire body, so token accounting and the exact bytes that produced an envelope are unrecoverable after the fact — this Phase 2 capture only exists because a recording transport was injected out-of-band. Option B (adapter diagnostics) would close this.
3. **Reasoning budget risk.** In the replay, 1,553 of 1,733 completion tokens were `reasoning_tokens`; `message.reasoning_content` (6,609 chars) is ignored by the adapter while `max_tokens` is 2048. A run that reasons longer can truncate before emitting `content` → `empty_provider_response`/`invalid_response`. Not fixed here.
4. **Timeout sensitivity.** The first replay attempt hit `httpcore.ReadTimeout` at the adapter default 60 s; the capture was completed with `timeout_ms=120_000` (the adapter maximum) — a capture-only deviation, flagged rather than treated as a fix. Cold-model latency therefore remains a real failure vector for the 60 s default.
5. **Evidence-path convention.** Brief evidence paths are workspace-relative (`spike_target.py`), while the closed spike's brief used Control-Plane-relative paths; the convention needs an explicit rule before provider evidence can be trusted across workspaces.
6. **Non-determinism.** Three calls on the same request produced three surface-different but contract-valid envelopes. Any acceptance policy that depends on exact envelope text will be unstable.

## 11. Artefacts (session `files/`)

- `phase2-brief.json` — the brief as used (canonical bytes).
- `phase2-target-before.json` — pre-run workspace contents + hashes.
- `phase2-target-after.json` — post-run contents + hashes + the spike's recorded envelope + work-dir listing.
- `phase2-provider-response.json` — same-request replay capture: wire status, usage, finish_reason, raw `message.content`, replay envelope, comparison to the spike envelope.
- `phase2_capture.py` — the replay capture script (key loaded in-process, never written).
- `phase2-journal.json` — both runs' hash-chained journal payloads.
- `phase2-verification-output.txt` — driver verification payloads, repeat run, standalone verification output, cleanup statement.
- `build_verification_output.py` — helper that assembled the verification file from the artefacts.
- `report.md` (this file).
