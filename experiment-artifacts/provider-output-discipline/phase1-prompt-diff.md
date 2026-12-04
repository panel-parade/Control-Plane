# Phase 1 — Option A prompt correction: before / after excerpts

Branch: `panel-parade-strata-invalid-response-diagnosis` (MADE-runtime)
Scope: prompt text only. No validator, envelope, lease, brief-schema, or adapter-failure-mapping change.

## 1. `runtime/coding_provider_v1.py` — `_CODING_ERROR_CODE_LIST` (new)

```
@@ -40,6 +40,9 @@ CODING_ERROR_CODES = frozenset(
         "unapproved_edit",
     }
 )
+# Published to providers so a blocked/failed envelope can only name a code the
+# envelope validator accepts.
+_CODING_ERROR_CODE_LIST = ", ".join(sorted(CODING_ERROR_CODES))
```

Rendered vocabulary (derived from the existing `CODING_ERROR_CODES` frozenset — no code added):
`budget_exceeded, file_changed, invalid_request, invalid_response, path_out_of_scope, provider_error, provider_unavailable, region_not_found, target_mismatch, unapproved_edit`

## 2. `runtime/coding_provider_v1.py` — `render_coding_prompt_v1` tail

Before (verbatim):

```
        "An edit replaces the inclusive line region [line_start, line_end] of the "
        "named file; use line_start=1 and line_end=0 to create a new file. Use "
        'outcome "no_change" when the evidence shows no edit is needed. Never edit '
        "files outside the workspace.\n"
        f"Coding request: {coding_request_json}"
```

After (verbatim):

```
        "named file; use line_start=1 and line_end=0 to create a new file. Never "
        "edit files outside the workspace.\n"
        'error_code must be null when outcome is "generated" or "no_change". '
        'error_code must be exactly one of these values when outcome is "blocked" '
        'or "failed": ' + _CODING_ERROR_CODE_LIST + ". No other error_code value "
        "is valid.\n"
        'Return "no_change" when the brief evidence shows no edit is needed. '
        'Return "blocked" with a permitted error_code when the brief has no '
        "evidence_bundle paths or its evidence is insufficient for a safe edit. "
        "Never invent an edit the brief evidence does not support.\n"
        f"Coding request: {coding_request_json}"
```

Emitted text diff (as the provider sees it):

- before: `…create a new file. Use outcome "no_change" when the evidence shows no edit is needed. Never edit files outside the workspace.`
- after: `…create a new file. Never edit files outside the workspace.` + `error_code must be null when outcome is "generated" or "no_change". error_code must be exactly one of these values when outcome is "blocked" or "failed": budget_exceeded, file_changed, invalid_request, invalid_response, path_out_of_scope, provider_error, provider_unavailable, region_not_found, target_mismatch, unapproved_edit. No other error_code value is valid.` + `Return "no_change" when the brief evidence shows no edit is needed. Return "blocked" with a permitted error_code when the brief has no evidence_bundle paths or its evidence is insufficient for a safe edit. Never invent an edit the brief evidence does not support.`

## 3. `runtime/helper_adapter_strata_v1.py` — `_STRATA_SYSTEM_INSTRUCTIONS`

Before (verbatim):

```
    "You are a coding provider running inside a MADE spike. You receive exactly "
    "one coding request whose only task input is a cp-brief-v1 brief. Base every "
    "edit on the brief's evidence_bundle paths and its done_criterion. Return one "
    "JSON object and no prose."
```

After (verbatim):

```
    "You are a coding provider running inside a MADE spike. You receive exactly "
    "one coding request whose only task input is a cp-brief-v1 brief. Any edit you "
    "return must be justified by the brief's evidence_bundle paths and its "
    "done_criterion. When the brief carries no evidence_bundle paths, or its "
    "evidence does not justify an edit, return outcome no_change or blocked with a "
    "permitted error_code instead of inventing an edit. Return one JSON object and "
    "no prose."
```

Emitted text diff: `Base every edit on the brief's evidence_bundle paths and its done_criterion.` → `Any edit you return must be justified by the brief's evidence_bundle paths and its done_criterion. When the brief carries no evidence_bundle paths, or its evidence does not justify an edit, return outcome no_change or blocked with a permitted error_code instead of inventing an edit.`

## What the contradiction was

The brief used by the failed live call has `evidence_bundle: []` and `evidence_gap: "true"`, while the system instruction demanded "Base every edit on the brief's evidence_bundle paths". With no evidence to base an edit on, the model chose the only coherent outcome (`blocked`) but had to invent an `error_code`; it emitted `evidence_gap`, which is not in `CODING_ERROR_CODES`, so `CodingEnvelopeV1.__post_init__` (`runtime/coding_provider_v1.py` L284-285) raised `CodingError("error_code must be a known coding error code")` and the adapter mapped it to `invalid_response`.

## Constraint compliance

- No change to `CODING_ERROR_CODES` membership, `CodingEnvelopeV1.__post_init__`, `matches_request`, adapter failure mapping, leases, scheduling, Control Plane, or `cp-brief-v1` structure.
- No new fields, no token accounting / `usage` parsing, no `response_format`, no tools.
- Validation is unchanged and still strict; the prompt is now explicit about it.
