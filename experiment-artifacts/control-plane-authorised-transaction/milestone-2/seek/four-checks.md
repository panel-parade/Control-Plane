# SEEK pre-grant checks

- Project `seek` points to `/home/wildo/projects/SEEK`; work item `seek-shared-slot-demo-01` targets `docs/shared-slot-seek.txt`.
- T1 transition accepted at audit 23; its single `evidence_refs` row points to that audit and stores `README.md#L1-L3@sha256:d80a251e6720a103106b7648288454814dd08c125fddbf4fa0138e8e4ff8860d`.
- Compiled brief: bundle `7475fe0c75828bf8553a379c41dd0f1b6061fbfaab7c275f6baa7f9d7ec39054`, 1821 canonical bytes, `evidence_gap: false`, non-empty `evidence_bundle`.
- Workspace evidence source: `/home/wildo/projects/SEEK/README.md`, 21514 raw bytes, SHA-256 `d80a251e6720a103106b7648288454814dd08c125fddbf4fa0138e8e4ff8860d`. The locator selects lines 1-3; the bytes were read from the actual WSL workspace through `\\wsl.localhost\Ubuntu-24.04\home\wildo\projects\SEEK\README.md`.
- Reproducibility command executed twice: `C:\Users\wildo\AppData\Local\Programs\Python\Python312\python.exe -c import hashlib; from pathlib import Path; p=Path(r'\\wsl.localhost\Ubuntu-24.04\home\wildo\projects\SEEK\README.md'); print(hashlib.sha256(p.read_bytes()).hexdigest())`. Both outputs: `d80a251e6720a103106b7648288454814dd08c125fddbf4fa0138e8e4ff8860d` and `d80a251e6720a103106b7648288454814dd08c125fddbf4fa0138e8e4ff8860d`.
- Target `docs/shared-slot-seek.txt` did not exist before execution. No lease granted; Control Plane did not contact the provider or dispatch MADE.
