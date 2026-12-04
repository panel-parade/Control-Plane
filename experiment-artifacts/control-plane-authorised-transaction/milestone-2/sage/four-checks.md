# SAGE pre-grant checks

- Project `sage` points to `/home/wildo/projects/SAGE`; work item `sage-shared-slot-demo-01` targets `docs/shared-slot-sage.txt`. SEEK lease was already closed before this SAGE T1 registration.
- T1 transition accepted at audit 27; its single `evidence_refs` row points to that audit and stores `README.md#L1-L3@sha256:5b0f89ac3a218016a8075873310bb6bb2e4e87a90d820d690a5b64db655c85c5`.
- Compiled brief: bundle `08143b6107201063246b1f41c00e2ba47030b3590e4eed6da58aa61db8fc2110`, 1821 canonical bytes, `evidence_gap: false`, non-empty `evidence_bundle`.
- Workspace evidence source: `/home/wildo/projects/SAGE/README.md`, 41553 raw bytes, SHA-256 `5b0f89ac3a218016a8075873310bb6bb2e4e87a90d820d690a5b64db655c85c5`; locator selects lines 1-3 from bytes read through `\\wsl.localhost\Ubuntu-24.04\home\wildo\projects\SAGE\README.md`. Target did not exist before execution.
- Reproducibility command executed twice: `C:\Users\wildo\AppData\Local\Programs\Python\Python312\python.exe -c import hashlib; from pathlib import Path; p=Path(r'\\wsl.localhost\Ubuntu-24.04\home\wildo\projects\SAGE\README.md'); print(hashlib.sha256(p.read_bytes()).hexdigest())`. Both outputs: `5b0f89ac3a218016a8075873310bb6bb2e4e87a90d820d690a5b64db655c85c5` and `5b0f89ac3a218016a8075873310bb6bb2e4e87a90d820d690a5b64db655c85c5`.
- Separate audit chains are recorded for SEEK work item `seek-shared-slot-demo-01` and SAGE work item `sage-shared-slot-demo-01`. No lease granted; Control Plane did not contact the provider or dispatch MADE.
