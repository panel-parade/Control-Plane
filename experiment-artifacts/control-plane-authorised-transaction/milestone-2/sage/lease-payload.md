# SAGE lease and payload

- Lease `lease-sage-shared-slot-demo-01-1`: granted `2026-12-04T19:57:08.283793+00:00`, deadline `2026-12-04T20:17:08.283793+00:00` (grant time + 1,200,000 ms); budget 6 calls / 1,200,000 ms.
- The 1,200,000-ms lease budget is a Control Plane scheduling parameter; provider request timeout is separately configured to 120,000 ms.
- Project `sage` maps to WSL workspace `/home/wildo/projects/SAGE`; target file `docs/shared-slot-sage.txt`.
- Provider ID `strata`, shared endpoint `http://127.0.0.1:47831/v1`. Control Plane did not contact the endpoint; coordinator will dispatch exactly one MADE execution.
- Input: `made-input.json`, 2355 bytes, SHA-256 `e49f14db8b346d900cd839f63b39dc6983cdd983cd4c8d500fbf813d4e2c1b14`. Brief bundle `6206e1f45599bdb70533e60e3e70183ac62590f3342b5d1d1c98ee723043ebe3`, 1821 canonical bytes.
- SEEK lease was already closed as completed before SAGE grant; no concurrent leases.
