# Contract mismatch — expected vs actual (live Strata coding call)

Expected = what MADE's adapter + coding-provider layers require.
Actual = raw HTTP 200 body captured from `127.0.0.1:18500/v1/chat/completions` for the
byte-exact reconstructed request (`files/probe-live-response-repro1.json`, `...repro2.json`).

## 1. Wire level (OpenAI-compatible chat completion)

| Item | MADE expects | Strata actually returned | Verdict |
|---|---|---|---|
| HTTP status | non-2xx → `_StrataHTTPError` (`_httpx_post` L96-97) → `provider_error` (L247-248) | 200 | OK |
| `content-type` | never inspected | `application/json` | not a factor |
| Body decodes as JSON object | required, else `response_not_json`/`response_not_object` (L103-110) → `provider_unavailable` (L249-250) | yes, 8,676 bytes, keys `choices, created, id, model, object, timings, usage` | OK (`timings` extra, ignored) |
| `choices` non-empty list | required (L115-117) | 1 choice, keys `finish_reason, index, message` | OK |
| `choice.message` dict | required (L118-121) | keys `content, reasoning_content, role` | OK (`reasoning_content` extra, never read) |
| `message.content` string | required (L122-126) | 460-char bare JSON object (no fence, no prose) | OK |
| `finish_reason` | not read by adapter | `stop` (not `length`) | OK — no truncation |
| `usage` | never read | `prompt_tokens 803`, `completion_tokens 1659` of which `reasoning_tokens 1553` | survives, uncaptured |
| `tools` / `function_calling` | not sent (`request_keys` = `max_tokens, messages, model, stream, temperature`) | not requested | not a factor |

## 2. Envelope level (`coding_envelope_v1`, `runtime/coding_provider_v1.py`)

| Field | MADE rule (file:line) | Actual value | Verdict |
|---|---|---|---|
| `schema_version` | `== "coding_envelope_v1"` (L327-328) | `coding_envelope_v1` | OK |
| `request_id` | identifier + must equal request (`matches_request` L355-360) | `req-seek-seek-observation-duplicate-check` | OK |
| `project_id` | identifier + must equal request | `seek` | OK |
| `work_id` | identifier + must equal request | `seek-observation-duplicate-check` | OK |
| `provider_id` | identifier + must equal request | `strata` | OK |
| `envelope_id` | optional identifier (L286-287) | `lease-seek-observation-duplicate-check-1` | OK |
| `model` | optional, <=128 chars (L288-289) | `strata` (repro2: `qwen3.6-plus`) | OK (never compared to request) |
| `outcome` | in `{generated,no_change,blocked,failed}` (L280-281) | `blocked` | OK |
| `error_code` for `blocked`/`failed` | must be non-null (L282-283) | `"evidence_gap"` (non-null) | OK |
| **`error_code` vocabulary** | **`error_code in CODING_ERROR_CODES` (L284-285; set at L29-41)** | **`"evidence_gap"` — not a member** | **FAIL → `CodingError: error_code must be a known coding error code`** |
| `summary` | <=1,024 chars (L290-291) | 133 chars | OK |
| `edits` | tuple, <=32, only with `generated`/`no_change` (L292-295) | `[]` | OK |
| envelope canonical size | <=262,144 bytes (L296-298) | ~460 bytes | OK |
| adapter gate `matches_request` | must be true (`helper_adapter_strata_v1.py` L256-257); compares `request_id`, `project_id`, `work_id` (`coding_provider_v1.py` L355-359) | all three equal the request | OK |
| adapter gate edits <= `max_edits` | L258-259 | 0 <= 6 | OK |
| adapter gate `generated` needs edits | L260-261 | outcome was `blocked` | not reached |

`CODING_ERROR_CODES` (closed set, `coding_provider_v1.py` L29-41):
`budget_exceeded, file_changed, invalid_request, invalid_response, path_out_of_scope, provider_error, provider_unavailable, region_not_found, target_mismatch, unapproved_edit`.

## 3. Actual provider content (verbatim, repro1)

```json
{"schema_version":"coding_envelope_v1","envelope_id":"lease-seek-observation-duplicate-check-1","request_id":"req-seek-seek-observation-duplicate-check","project_id":"seek","work_id":"seek-observation-duplicate-check","provider_id":"strata","model":"strata","outcome":"blocked","summary":"Evidence bundle is empty and evidence_gap is true; cannot safely edit investigation gate behavior or tests without evidence paths.","error_code":"evidence_gap","edits":[]}
```

## 4. Counterfactuals measured live (same endpoint, same brief, temperature 0.0)

| Probe | Change | `outcome` | `error_code` | Adapter replay |
|---|---|---|---|---|
| `main` (`probe-live-response-repro1.json`) | none — byte-exact reconstruction | `blocked` | `evidence_gap` | `invalid_response` |
| `main` (`...repro2.json`) | none (repeat) | `blocked` | `evidence_gap` | `invalid_response` |
| `enumfix` (`probe-response-enumfix.json`) | prompt states the 10 allowed `error_code` tokens | `no_change` | `null` | **passes** |
| `jsonfmt` (`probe-response-format-json.json`) | wire adds `response_format: {"type":"json_object"}` | `no_change` | `null` | **passes** |
