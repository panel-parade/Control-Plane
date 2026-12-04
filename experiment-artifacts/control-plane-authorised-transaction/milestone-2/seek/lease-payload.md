# SEEK lease and payload

- Lease `lease-seek-shared-slot-demo-01-1`: granted `2026-12-04T19:48:46.502055+00:00`, deadline `2026-12-04T20:08:46.502055+00:00` (grant time + 1,200,000 ms); budget 6 calls / 1,200,000 ms.
- The 1,200,000-ms lease budget is a Control Plane scheduling parameter; provider request timeout is separately configured to 120,000 ms.
- Project `seek` maps to WSL workspace `/home/wildo/projects/SEEK`; target file `docs/shared-slot-seek.txt`.
- Provider ID `strata`, shared endpoint `http://127.0.0.1:47831/v1`. Control Plane did not contact the endpoint; coordinator will dispatch exactly one MADE execution.
- Input: `made-input.json`, 2355 bytes, SHA-256 `192596ad7efb1177620cc3b1d0c2b47cc17f0b81543f83a831f06d4e71ca0ff8`. Brief bundle `fb4347d6a29baa2afb0e663a859975845db9a14a2aed7a83da7bfdf29ce91e8c`, 1821 canonical bytes.
- No SAGE work item or lease created before SEEK closes.
