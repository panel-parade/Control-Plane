# Request path — Control Plane brief to `invalid_response`

```mermaid
flowchart TD
  CP["Control Plane brief<br/>lease-request.json<br/>1,141 B canonical, bundle 4b1dc5a8"]
  NORM["Normalised cp-brief-v1 document<br/>1,169 chars, content_sha256 98491ace<br/>observations stringified, evidence_gap 'true'"]
  LOAD["driver.py L233<br/>CpBriefV1.load(brief_path)"]
  JRNL["driver.py L263-272<br/>journal spike.brief.loaded"]
  REQ["driver.py L301-309<br/>CodingRequestV1<br/>lease id as envelope_id, max_edits 6"]
  PROMPT["coding_provider_v1.py L112<br/>render_coding_prompt_v1<br/>2,478 chars: template shows error_code:null,<br/>never lists CODING_ERROR_CODES"]
  PAY["helper_adapter_strata_v1.py L226-240<br/>payload 3,193 B<br/>no tools, no response_format"]
  POST["L243-246 POST 127.0.0.1:18500/v1/chat/completions<br/>HTTP 200, provider_elapsed_ms 19045"]
  BODY["Strata body 8,676 B<br/>content = 460 B JSON envelope<br/>reasoning_content 7,367 B (ignored)<br/>finish_reason stop"]
  EXTRACT["_extract_message_content L114-126<br/>content only -> _strip_code_fence L130"]
  PARSE["L252-253 CodingEnvelopeV1.from_json"]
  GUARD["coding_provider_v1.py L284-285<br/>'evidence_gap' not in CODING_ERROR_CODES (L29-41)"]
  RAISE["CodingError: error_code must be<br/>a known coding error code"]
  CATCH["L254-255 except (_StrataTransportError, CodingError)<br/>-> invalid_response"]
  REC["driver L314/L325/L330-335<br/>last_failure invalid_response,<br/>envelope outcome failed, 0 edits"]
  EXIT["driver L363-367 + L428-431<br/>verification unverified -> exit 2,<br/>lease parked used_calls 1"]

  CP --> NORM --> LOAD
  LOAD --> JRNL
  LOAD --> REQ --> PROMPT --> PAY --> POST --> BODY --> EXTRACT --> PARSE --> GUARD --> RAISE --> CATCH --> REC --> EXIT

  RULE["Not the mechanism: 200 OK (not provider_error),<br/>JSON-decodable (not provider_unavailable),<br/>finish_reason stop, no fence, content non-empty,<br/>no tools, identity fields matched"]
  RULE -.-> PARSE
```
