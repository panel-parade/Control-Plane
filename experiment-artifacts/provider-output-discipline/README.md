# Provider Output Discipline — evidence capture

Phase of the Control-Plane / MADE one-slot spike programme that diagnoses **why the live Strata
coding-provider call failed with `invalid_response`** (`provider_elapsed_ms` 19,045, zero edits, lease
`used_calls = 1`, lease `outcome = parked`, spike exit 2 on the `seek` /
`seek-observation-duplicate-check` item), and then proves that the same endpoint, model and request
shape can produce a contract-valid, verified provider edit.

Everything here is **evidence only**: no production, schema, runtime, harness or ADR file is changed by
this capture. The artefacts were copied byte-for-byte out of the diagnosis session's files folder
(`C:\Users\wildo\.copilot\session-state\4e45a80e-5a38-4165-a7cd-f862823569dc\files`) so they live in the
repository under `experiment-artifacts/` rather than only in session state.

Every file is listed with byte size and SHA-256 in [`MANIFEST.json`](MANIFEST.json). `.gitattributes`
disables EOL conversion for this directory: 23 of the 24 captures carry CRLF line endings and one
carries a UTF-8 BOM, all preserved verbatim.

## Phase 1 — root cause of `invalid_response`

Committed on the MADE repository: `29e6ac0621a615752ebe74c111adf23bb693328d` on branch
`panel-parade-strata-invalid-response-diagnosis`.

Root cause (full write-up: [`diagnosis-strata-invalid-response.md`](diagnosis-strata-invalid-response.md)
§1, [`contract-mismatch.md`](contract-mismatch.md)):

Strata answered **HTTP 200** whose `choices[0].message.content` was well-formed, identity-correct
`coding_envelope_v1` JSON containing

```
"outcome": "blocked", "error_code": "evidence_gap", "edits": []
```

`error_code` must belong to the closed set `CODING_ERROR_CODES` (`runtime/coding_provider_v1.py` L29-41);
`evidence_gap` is not a member. `CodingEnvelopeV1.__post_init__` therefore raised
`CodingError("error_code must be a known coding error code")` (L284-285), and the adapter catch-all at
`runtime/helper_adapter_strata_v1.py` L254-255 collapses **any** `CodingError` from
`CodingEnvelopeV1.from_json` into the single code `invalid_response`. Nothing else in the chain failed:
the wire body decoded, the content was bare JSON with no code fence, `finish_reason` was `stop`, the
content was non-empty, and `matches_request` passed. It is a **vocabulary violation inside an otherwise
contract-shaped envelope** — the provider correctly reported the brief's empty `evidence_bundle` using a
word the contract does not have.

Phase 1 evidence: the before/after prompts and their diff, the live 200 response body, the validation
result, four counterfactual probes (enum-fix vocabulary, `response_format`, repeats) and the model list.
Reproduced live twice at `temperature 0.0`.

## Phase 2 — a verified provider edit

Two consecutive spike-driver runs through the real path
(`CpBriefV1 → LeaseGate/QueueManager → CodingRequestV1 → render_coding_prompt_v1 →
StrataCodingProviderV1 → CodingEnvelopeV1 → apply_coding_edits → run_verification`) both produced
`provider_outcome = generated`, `provider_error_code = null`, **1 edit applied**
(`widget_report.py`), 0 rejected, `verification.verified = true` (returncode 0), driver exit 0 —
11,085 ms and 13,035 ms. `invalid_response` did not occur. Details:
[`phase2-report.md`](phase2-report.md), journal in [`phase2-journal.json`](phase2-journal.json).

Caveat recorded by the phase itself: the lease (`lease-panel-parade-phase2-verified-edit`) was **local and
self-granted** (`--approve-edits`, in-process approver, `keep_alive_seconds 120`, ended `completed`, queue
`succeeded`). This is not an end-to-end Control-Plane lease grant or CP writeback, so it proves envelope
and workspace discipline, not cross-project lease authority.

## Secret scan

Before copying, all 24 captures were scanned for the Strata bearer key (`Bearer`, `authoriz*`,
`api[_-]?key`, `MADE_STRATA_API_KEY`, `sk-…`, `secret`, `token`). No key value is present in any file:
`phase2-provider-response.json` records only header *names* (`transport.request_header_names` =
`["authorization", …]`) and `phase2-report.md` / `diagnosis-strata-invalid-response.md` likewise name
headers and environment variables without values. **No redaction was required or performed**; copies are
byte-identical to their sources (verified per-file after copying, and again against the committed blobs).

## Cross-check against the Control-Plane-side reconstruction

`reconstructed-user-prompt.txt` (2,478 bytes, SHA-256
`f72cfb00d6132fd0124acf45433859761def55a56d4d37373b67068b2960b410`) is byte-identical to the user prompt
independently reconstructed on the Control-Plane side from `experiment-artifacts/final-lease-live-strata/lease-request.json`.
The two reconstructions of the failed request therefore agree byte-for-byte.
