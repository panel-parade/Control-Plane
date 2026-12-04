# Provider Output Discipline — Strata `invalid_response` diagnosis

Scope: evidence gathering only. No repository file was read-and-modified, created, committed,
pushed, or fixed. All new artefacts are in the session files folder. Repo paths cited below were
read-only from the MADE worktree `panel-parade-refactored-goggles`; Control Plane artefacts were
read-only from the Control Plane worktree `panel-parade-super-barnacle`.

---

## 1. Root Cause (single mechanism)

Strata answered **HTTP 200** whose `choices[0].message.content` was a well-formed,
identity-correct `coding_envelope_v1` JSON object with

```
"outcome":"blocked", "error_code":"evidence_gap", "edits":[]
```

`error_code` must be a member of the closed set `CODING_ERROR_CODES`
(`runtime/coding_provider_v1.py` L29-41); `evidence_gap` is not. `CodingEnvelopeV1.__post_init__`
therefore raised `CodingError("error_code must be a known coding error code")` (L284-285), and the
adapter's catch-all at `runtime/helper_adapter_strata_v1.py` L254-255 converts **any**
`CodingError` raised by `CodingEnvelopeV1.from_json` into the single code **`invalid_response`**.

Nothing else in the chain failed: the wire response was decodable, the content was bare JSON with
no fence, `finish_reason` was `stop`, the content was non-empty, and `matches_request` passed.
The failure is a **vocabulary violation inside an otherwise contract-shaped envelope**.

Reproduced twice live (see §4). Two minimal variations — prompt-side vocabulary, and wire-side
`response_format` — both produced contract-valid envelopes from the same endpoint and the same brief.

---

## 2. What MADE required (file + line evidence)

Wire layer (`runtime/helper_adapter_strata_v1.py`):

| Line | Requirement | Failure code if violated |
|---|---|---|
| L31 | `DEFAULT_STRATA_BASE_URL = "http://127.0.0.1:18500/v1"`, loopback-only validation L53-71 | `CodingError` at construction |
| L32-34 | `MADE_STRATA_API_KEY`, `MADE_STRATA_MODEL`, `MADE_STRATA_BASE_URL` (no dotenv loader in MADE) | key absent ⇒ no `authorization` header (L238-239); model supplied for this run as `--strata-model` **and** `MADE_STRATA_MODEL` = `qwen3.8-flash-next-iq3_xxs`, so the probes used the same model id; an empty model id would raise `Strata model ID is invalid` (L43, L74-78, L149-150) |
| L39 | `max_output_tokens` default 2,048 (driver never overrides — `tools/spike/driver.py` L138-143) | — |
| L40 | wire response <= 524,288 B | `response_too_large` → `provider_unavailable` |
| L96-97 | non-2xx → `_StrataHTTPError` | `provider_error` (L247-248) |
| L103-110 | JSON-decodable object | `response_not_json` / `response_not_object` → `provider_unavailable` (L249-250) |
| L114-126 | `choices[0].message.content` must be a **string** (`usage`, `finish_reason`, `reasoning_content`, `timings` are never read) | `response_without_choices` / `malformed_choice` / `choice_without_message` / `message_without_content` → `invalid_response` (L254-255) |
| L130-135 | leading triple-backtick fence stripped only when text starts with ` ``` ` **and** has >= 3 lines | — |
| L240-241 | request payload <= `MAX_CODING_REQUEST_BYTES` 32,768 | `invalid_request` |
| **L252-255** | **`CodingEnvelopeV1.from_json(...)` must not raise** | **`invalid_response`** |
| L256-261 | `matches_request`, `len(edits) <= max_edits`, `generated` must carry edits | `invalid_response` |

Envelope schema (`runtime/coding_provider_v1.py`): `CODING_SCHEMA_VERSION "1.0.0"` (L24),
`CODING_ENVELOPE_SCHEMA "coding_envelope_v1"` (L26), `CODING_OUTCOMES` (L28),
**`CODING_ERROR_CODES` = {budget_exceeded, file_changed, invalid_request, invalid_response,
path_out_of_scope, provider_error, provider_unavailable, region_not_found, target_mismatch,
unapproved_edit}** (L29-41); `blocked`/`failed` require non-null `error_code` (L282-283); **`error_code`
must be in that set (L284-285)**; summary <= 1,024 (L290-291); edits <= 32 and only with
`generated`/`no_change` (L292-295); envelope <= 262,144 B (L296-298).

The prompt the model was given (`render_coding_prompt_v1`, L112-135 + `_STRATA_SYSTEM_INSTRUCTIONS`
L45-50) shows the template `"error_code":null` and **never enumerates the permitted tokens**, while
instructing "Base every edit on the brief's evidence_bundle paths" — the brief carried
`"evidence_bundle":[]` and `"evidence_gap":"true"`. Full text: `files/reconstructed-user-prompt.txt`.

---

## 3. What Strata actually returned

The spike retained no raw provider body. `made-runtime-spike-evidence\made-live-strata-log-evidence.md`
L7: "The raw provider response body was not retained. The temporary driver work directory, which held
the raw envelope/request files, was removed after extracting sanitized evidence. The adapter report
contains only the error code and usage receipt." What survived is the outcome triple
`provider_outcome: "failed"`, `provider_error_code: "invalid_response"`, `provider_elapsed_ms: 19045`
(`made-live-strata-report-extract.json` L9-11; identical in `made-live-strata-run2.stdout.json` L63-66
and `made-live-strata-run-summary.json` L20-22). The spike temp work dir no longer exists. So the
response was recovered by re-executing a byte-exact reconstruction:

1. **Brief recovered exactly.** Enumerating the plausible normalisations of the Control Plane brief
   (`experiment-artifacts\final-lease-live-strata\lease-request.json`, 1,141 B canonical, bundle
   `4b1dc5a8…`) against the MADE journal's `spike.brief.loaded {char_count:1169,
   brief_sha256:98491ace…}` (`made-runtime-spike-evidence\made-live-strata-trace.json`) gives a
   unique hit: each `relevant_observations` object rendered as compact canonical JSON text and
   `evidence_gap` stringified to `"true"` (`files/brief_fit.py`, `files/reconstruction-summary.json`).
   Both the char count **and** the content SHA-256 match, so the loaded document is
   `98491aced252311b7fb18160eb2b36dfc43954e3c61303528f4a379066806168`, 1,169 chars — the same value
   the spike itself reported (`made-live-strata-report-extract.json` L6).
   Note the CP export itself is *not* loadable by `CpBriefV1` (it uses `schema`, not
   `schema_version`; `cp_brief_v1.py` L33-48, L199-256), so a normalised cp-brief-v1 document was
   what the driver actually loaded — consistent with `driver.py` L233 calling `CpBriefV1.load`
   directly, and with `made-live-strata-commands.json` being hand-recorded (it records a
   `--control-plane-lease` flag that does not exist anywhere in MADE).
2. **Wire request rebuilt** (`files/reconstruct_final.py`, `files/reconstructed-strata-request.json`):
   `CodingRequestV1` canonical JSON 1,612 chars (`request_id
   "req-seek-seek-observation-duplicate-check"`, `envelope_id`/lease
   `lease-seek-observation-duplicate-check-1`, `max_edits 6` from `budget.max_model_calls 6`);
   prompt 2,478 chars; payload 3,193 bytes with keys **`max_tokens 2048, messages, model,
   stream false, temperature 0.0`** — **no `tools`, no `function_call`, no `response_format`**.
3. **Live probe** (`files/probe_strata.py`; key loaded in-process from the Strata instance config,
   never printed or written) → HTTP 200, `content-type: application/json`, 8,676 B, 15,917 ms,
   `usage.prompt_tokens = 803` — **exactly the 803 recorded for the spike call in the Strata log**,
   `completion_tokens 1659` of which `reasoning_tokens 1553`, `finish_reason "stop"`, and the
   460-char JSON envelope quoted in §1.

Verbatim `content` (`files/probe-live-response-repro1.json`):

```json
{"schema_version":"coding_envelope_v1","envelope_id":"lease-seek-observation-duplicate-check-1","request_id":"req-seek-seek-observation-duplicate-check","project_id":"seek","work_id":"seek-observation-duplicate-check","provider_id":"strata","model":"strata","outcome":"blocked","summary":"Evidence bundle is empty and evidence_gap is true; cannot safely edit investigation gate behavior or tests without evidence paths.","error_code":"evidence_gap","edits":[]}
```

The model's own reasoning (`message.reasoning_content`, 7,367 chars, discarded by the adapter) opens:
*"…The request has evidence_gap true and empty evidence bundle. So cannot read evidence… We must
return valid JSON… outcome blocked because cannot proceed without evidence…"* — i.e. the model
deliberately chose `blocked` and then named its error with the brief's own field name.

---

## 4. Reproduction and counterfactuals (all live, temperature 0.0)

| Probe | Artefact | prompt_tokens | completion (reasoning) | ms | envelope | adapter replay |
|---|---|---|---|---|---|---|
| `main` (exact reconstruction) | `probe-live-response.json`, byte-identical copy `probe-live-response-repro1.json` | **803** | 1,659 (1,553) | 15,917 | `blocked` / `evidence_gap` (460-char content) | **`invalid_response`** |
| `main` repeat | `probe-live-response-repro2.json` | **803** | 1,666 (1,553) | 16,584 | `blocked` / `evidence_gap` (485 chars; model label `qwen3.6-plus`) | **`invalid_response`** |
| `enumfix` (prompt lists the 10 codes) | `probe-response-enumfix.json` | 874 | 1,576 (1,473) | 15,391 | `no_change` / `null` (421 chars) | passes |
| `jsonfmt` (wire `response_format json_object`) | `probe-response-format-json.json` | 870 | 1,663 (1,553) | 17,239 | `no_change` / `null` (478 chars) | passes |
| `models` health | `probe-models.json` | — | — | — | — | endpoint healthy: `qwen3.8-flash-next-iq3_xxs`, `status loaded`, context 131,072 |

Determinism: identical input produced the identical violation in two distinct executions (15,917 ms
and 16,584 ms; `probe-live-response-repro1.json` is a byte-identical copy of the first capture), and
both mitigations landed on a contract-valid envelope. The in-process replay ran the adapter's own
parse path (`_extract_message_content` → `_strip_code_fence` → `CodingEnvelopeV1.from_json`, adapter
L252-255) via `probe_strata.py::replay_through_adapter`, reporting stage
`CodingEnvelopeV1.from_json` with `CodingError: error_code must be a known coding error code`; the
`matches_request` comparisons (adapter L256-257) were checked separately by comparing the replay's
reported `request_id`/`project_id`/`work_id`/`provider_id` against the request.

Attribution to the spike call: `made-live-strata-provider-token-extract.json` records a baseline of
7,550 log lines before the live window and 7,572 after it, so the spike's server record must be one
of the 22 appended lines (7,551-7,572). Exactly four aggregate prompt records were appended, at lines
7552, 7557, 7562 and 7568, with 803, 2,357, 98,471 and 99,957 prompt tokens. Line 7552 is
`prompt 803 tokens = 0 reused + 803 read in 884 ms (908.3 tok/s), 1536 generated in 14220 ms
(108.0 tok/s), drafts accepted 612 of 714, 1 checkpoints` — the Control Plane explicitly declined to
attribute it ("timing does not establish a match"). The reconstruction closes that gap: the byte-exact
payload tokenises to **803 prompt tokens**, and no other appended record has that count, so line 7552
is the spike call and the diagnosis is about the spike's own request. MADE's client-side
`provider_elapsed_ms 19045` versus the server-side 15,104 ms leaves ≈3.9 s of HTTP/queue/first-token
overhead, consistent with my probes' client side (15.4-17.2 s).

Generation is not bit-deterministic on this server: the spike generated 1,536 tokens, my identical
repeats 1,659 and 1,666 (speculative drafting, `drafts accepted 612 of 714`). So the original
envelope's exact wording is not recoverable; what is established is that the byte-exact prompt yields
`outcome "blocked"` with `error_code "evidence_gap"` on every execution attempted.

---

## 5. Candidate causes, checked directly

| Candidate | Verdict | Evidence |
|---|---|---|
| Free-form prose / markdown-fenced JSON | **No** | content begins `{"schema_version"`; `_strip_code_fence` reported `fence_stripped: false` in all probes |
| Reasoning/thinking blocks leaking into `content` | **No** | reasoning is a separate `reasoning_content` field (7,039-8,025 chars) that the adapter never reads (L114-126); `content` is pure JSON |
| Truncation / max-tokens / `finish_reason` | **No** | `finish_reason "stop"`; 1,576-1,666 completion tokens <= 2,048 requested. Latent risk only: reasoning consumes the same budget, leaving ~380-470 content tokens |
| Tools / function-calling unsupported by endpoint | **No** | payload carried no `tools`/`tool_choice`/`function_call` keys |
| `content-type` or non-standard fields breaking parsing | **No** | `application/json`, JSON-decodable; `timings` and `reasoning_content` are extras the adapter ignores. Had decoding failed the code would have been `provider_unavailable`, not `invalid_response` |
| Empty `content` from a 19 s call | **No** | 421-485 chars in the captured bodies; the logged 1,536 generated tokens show a substantial completion for the spike |
| Auth / status / provider outage | **No** | HTTP 200 on every probe; 401 or any non-2xx maps to `provider_error`, transport failure to `provider_unavailable` |
| Identity/size gates (`matches_request`, `max_edits`, `generated` without edits) | **No** | all identity fields equal the request; `edits` 0 <= 6; outcome was `blocked` |
| **`error_code` outside `CODING_ERROR_CODES`** | **Yes — primary** | §1, §3, §4; `coding_provider_v1.py` L29-41, L284-285; `helper_adapter_strata_v1.py` L252-255 |

## 6. Classification

* **Primary: envelope-related / contract violation.** The provider's envelope used an
  out-of-vocabulary `error_code`; MADE's closed-enum validation rejected it and the adapter
  flattened the rejection to `invalid_response`.
* **Secondary: prompt-related.** `render_coding_prompt_v1` (L112-135) never states the permitted
  `error_code` tokens, and `_STRATA_SYSTEM_INSTRUCTIONS` (L45-50) ties edits to
  `evidence_bundle` paths — empty here — while the brief's text supplies the exact token
  `evidence_gap`. That is what made the model emit an illegal code rather than a legal one.
* **Contributing (not causal): provider/model-related.** A reasoning-tuned model given an empty
  evidence bundle and `evidence_gap:"true"` deterministically chose `blocked`, and `blocked`
  *requires* a non-null `error_code` (L282-283), which forces a choice from a vocabulary the model
  was never told.
* **Contributing (diagnosability only): adapter-related.** L254-255 collapses every validation
  message into one opaque `invalid_response` and discards `usage`/`finish_reason`/`reasoning_content`,
  which is why the spike left no evidence of what the provider actually said.
* **Not** prompt-token-related, **not** truncation, **not** tools, **not** content-type, **not**
  empty content, **not** auth.

## 7. Ranked corrective options (described, not implemented)

**A — Prompt/contract-side: publish the closed vocabulary (recommended).**
Add the ten permitted `error_code` tokens (and "non-null only when outcome is `blocked` or
`failed`") to `render_coding_prompt_v1` / `_STRATA_SYSTEM_INSTRUCTIONS`, and stop instructing the
model to base edits on `evidence_bundle` paths when the bundle is empty. No wire change, no schema
change, validation stays strict. Proven live: probe `enumfix` produced
`outcome "no_change"`, `error_code null`, replay passed.

**B — Adapter-side: make `invalid_response` diagnostic and steer format.**
(i) Attach the raw provider body (truncated), `finish_reason`, `usage` and a
`reasoning_content`-present flag to the failure artefact so `invalid_response` is no longer a
black box; (ii) map the specific `CodingError` message to a distinct stage/detail instead of
flattening everything to one code; (iii) optionally send
`response_format: {"type":"json_object"}` — accepted by this endpoint and proven to yield a
contract-valid envelope (probe `jsonfmt`). Heavier than A and touches ADR-governed adapter
behaviour. (i)/(ii) are the valuable half: because nothing raw was retained, the only way to learn
what the provider actually said was to re-execute the request — which is exactly what this diagnosis
had to do.

**C — Provider/model-side: output configuration.**
Cap or disable reasoning effort for coding calls, or raise `max_output_tokens` above 2,048 to
protect content headroom (1,473-1,553 of the 2,048 requested tokens went to reasoning in every
probe). Lowest
value here: no truncation occurred, reasoning is delivered in a separate field, and it does not
address the vocabulary violation.

**Recommendation: A**, hardened by **B(i)/(ii)** (raw-body + specific-code capture). A removes the
violation at its source at prompt-text cost only; B's evidence capture prevents the next
`invalid_response` from being undiagnosable. Do not implement anything in this spike lane.

## 8. Caveats

* The original raw body was never persisted; the quoted response is a **faithful re-execution** of a
  byte-exact reconstruction, not the original capture. Byte-exactness is established at the brief
  level (char_count 1,169 **and** content_sha256 98491aced252… matched the spike's own journal and
  report) and at the wire level (the reconstructed payload tokenises to the 803 prompt tokens of the
  only plausible appended log record). Server generation is not bit-identical (1,536 vs 1,659/1,666
  generated tokens), so the original envelope's exact wording is unrecoverable; the violation itself
  reproduced identically on every attempt.
* Timing correlation (19,045 ms MADE vs 15,104 ms logged) is corroborating only; the Strata log has no
  timestamps and is shared with the desktop app, and the Control Plane explicitly refused to attribute
  a log record to the spike on timing alone. The token-count match is the attribution evidence.
* The Strata instance-config key cited in the work item (`448f2769-…json`) no longer exists; the
  live endpoint is served by `b3a6d6cd-8d88-4b88-b75b-2f5bdd77fe14.json` (same model, port 18500).
  The key was read in-process only and is not present in any artefact.
* `made-live-strata-commands.json` is a hand-recorded command pair, not captured argv. It does record
  `--provider strata`, `--strata-model qwen3.8-flash-next-iq3_xxs`,
  `--strata-base-url http://127.0.0.1:18500/v1`, `--approve-edits` and phases with exit codes 9
  (deliberate kill-after-request) then 2. But it names `--control-plane-lease`, a flag MADE's driver
  argparse does not define, and it points `--brief` at `lease-request.json`, which `CpBriefV1.load`
  rejects (`BriefError: brief has fields outside cp-brief-v1: ['schema']`) — the Control Plane export
  uses `schema`, object-valued `relevant_observations` and a boolean `evidence_gap`. MADE has no
  CP-bundle → cp-brief-v1 normaliser under `tools/`, so a normalised cp-brief-v1 document (the one
  reconstructed byte-exactly in §3) was what the driver actually consumed. The artefact also omits
  `MADE_STRATA_API_KEY`, although a bearer key must have been supplied through the environment since
  MADE has no dotenv loader and the call authenticated.

## 9. Artefacts (session files folder)

| File | Purpose |
|---|---|
| `diagnosis-strata-invalid-response.md` | this report |
| `contract-mismatch.md` | expected-vs-actual side-by-side, wire + envelope level |
| `request-path-diagram.md` | Mermaid trace: CP brief → normalisation → driver → adapter → Strata → validation → `invalid_response` → exit 2 / lease parked |
| `reconstructed-strata-request.json` | exact chat-completions payload + brief/request identity |
| `reconstructed-user-prompt.txt` | exact 2,478-char user prompt sent to the model |
| `reconstruction-summary.json` | brief exact-match proof + payload facts |
| `brief_fit.py` | search that recovered the byte-exact loaded brief |
| `reconstruct_final.py` | brief → `CodingRequestV1` → prompt → payload reconstruction |
| `reconstruct_request.py`, `reconstruct_request2.py` | superseded attempts (proved the CP export is not cp-brief-v1 shaped) |
| `probe_strata.py` | read-only probe driver + in-process adapter replay (key never printed) |
| `probe-models.json` | endpoint/model health |
| `probe-live-response.json`, `probe-live-response-repro1.json` | reproduced `invalid_response` body (identical captures of the first faithful re-execution) |
| `probe-live-response-repro2.json` | independent repeat — same violation |
| `probe-response-enumfix.json` | counterfactual A: vocabulary in the prompt → contract-valid |
| `probe-response-format-json.json` | counterfactual B(iii): `response_format` → contract-valid |
