Coding provider evidence paths are resolved relative to the provider workspace root.
# MADE Runtime Structure

## MADE 7.3 architecture contracts

The local-first MADE 7.3 authority and preparation contracts are indexed in
[`docs/architecture/index.md`](docs/architecture/index.md). They define the
Envelope Authority, Synchroniser, RouterV7, bounded local-LLM helper, replay
authority, compatibility freeze, and post-hardware runtime skeleton boundary.
The current VPS remains a legacy V7 reference and is not required for 7.3.

## Codespaces VPS parity

The repository includes a Debian 12-based devcontainer under `.devcontainer/`. It
matches the tracked VPS deployment contract: Linux, Bash, Python 3.12, a direct
Uvicorn process, and the command-line utilities used by the harness and debug loop.
It also installs Node 22, Rust, and the WebKit/GTK build libraries required by the
Tauri GUI.

The container does not run systemd or nginx. Those remain host-level VPS services;
the equivalent Codespaces API process is:

```bash
python -m src.server.api_v1.runner
```

After the container is created, inspect the detected environment with:

```bash
bash .devcontainer/diagnose.sh
```

Useful parity commands are:

```bash
python harness_runner.py --list
python harness_runner.py --select 1
printf '%s\n' 'summarise entropy' | made-repl-gpt --base-url http://127.0.0.1:8000 --routing-mode auto
bash tools/debug_loop.sh
npm --prefix gui run dev -- --host 0.0.0.0
```

The image never copies `.env` or embeds credentials. Without an explicitly supplied
`MADE_GPT_API_KEY` or `OPENAI_API_KEY`, generation stays deterministic/offline. Add
the key as a Codespaces secret only when live Luna-compatible calls are required.

- The V7 harness is selection-based and does not run tests automatically:
  `python harness_runner.py --list` lists tests, `python harness_runner.py --select 1`
  runs a numbered test, and `python harness_runner.py --user "your task"` runs one
  user-defined task. Running `python harness_runner.py` starts interactive selection.

- `cli/` — authoritative root-level CLI package, including the V7 HTTP client and GPT REPL
- `agent/` — Active MADE V6 runtime (used by tests and production)
- `src/agent/` — Legacy V1–V5 runtime preserved for reference

Python imports only from `agent/` because PYTHONPATH does not include src/.

## Diagnosing CLI import shadowing

The root-level `cli/` package is included by the editable install and is the only
authoritative location for `cli.api_client`. To identify the module loaded by pytest, run:

```text
python -c "import cli, cli.api_client as m; print(cli.__file__); print(m.__file__); print(m.MadeApiClient._request.__code__.co_filename)"
python -m pytest cli/tests/test_api_client.py -q
```

All three paths must resolve inside this checkout. If an old installation or build artifact
is reported, remove only the generated `build/`, `dist/`, `*.egg-info/`, and `__pycache__/`
directories, then reinstall from the checkout:

```text
python -m pip uninstall -y made-runtime
python -m pip install -e .
```

Run pytest from the repository root. `pytest.ini` is the active configuration; `.pytest.ini`
is retained only for legacy tooling and is not authoritative when `pytest.ini` exists.

## Offline MADE V7 diagnostics

The repository-embedded diagnostics package checks frontend, backend, and integration source,
schema, and fixture contracts without credentials or a live server:

```text
python -m diagnostics
python -m diagnostics --module frontend --format markdown
python -m diagnostics --json-output diagnostics.json --markdown-output diagnostics.md
```

Use `--strict` when a failing check should produce a non-zero exit code. The optional
`--playwright --base-url URL` probe is never run by default and does not start a server.

## Autonomous MADE V7 iteration

Phase 6 can repeatedly run diagnostics, hand the stable Phase 5 bundle to a fixer, and
rerun diagnostics after the fixer applies a change. The loop is bounded and stops on a
passing snapshot, a fixer no-op, a fixer error, or `--max-iterations`:

```text
python -m diagnostics.phase6_iteration `
  --root . `
  --diagnostics-command "python -m diagnostics --root {root} --json-output {snapshot}" `
  --fix-command "python tools/apply_diagnostics_fix.py --bundle {bundle} --prompt {prompt}" `
  --max-iterations 3 `
  --json-output diagnostics-iteration-result.json
```

Commands are explicitly supplied by the caller and may use `{root}`, `{snapshot}`,
`{bundle}`, `{prompt}`, and `{iteration}` placeholders. A patch-producing agent can
write `{root}/.diagnostics-iteration/fix.patch`; the bundled
`tools/apply_diagnostics_fix.py` validates and applies that patch, returning a no-change
status when no patch is available. The next diagnostic run then confirms whether the
applied fix resolved the failure.

## Opt-in V7 execution intent routing

Natural-language execution is disabled by default. To infer an execution behaviour, call
`EventLoopV7.run(..., routing_mode="auto")` (or `mode="auto"`) and provide the operation
parameters in `metadata["vps_parameters"]` with an injected `VPSAgentV7`.

T10 generative tasks use the behaviour-free path
`NL -> GPT Action Schema -> MintV7 -> FS -> Envelope -> Doctor/SafeDoctor -> Convergence -> VPS`.
The public V7 event loop composes the environment-based GPT transport when credentials are
available; without credentials it remains deterministic. Explicit GPT adapter injection still
takes precedence, and a GPT transport may be injected for native action inference. Action labels
are schema values only and do not restore behaviour modules or behaviour metadata.

For live natural-language generation, set `MADE_GPT_API_KEY` (or the standard
`OPENAI_API_KEY`) and optionally `MADE_GPT_API_BASE`/`OPENAI_API_BASE_URL`/
`OPENAI_BASE_URL` and
`MADE_GPT_MODEL`/`OPENAI_MODEL`. MADE-specific variables take precedence. The default
OpenAI-compatible model is `gpt-6-luna`.
Without an API key, the runtime stays deterministic and does not claim to fulfill arbitrary
natural-language requests.

Live generative calls use a deterministic capability profile and shape prompts
before transport invocation. Empty or malformed provider responses receive one
reduced retry; if that also fails, safe NL-GEN mode returns a short direct
answer without planner or structured-renderer stages. The V7 generative
envelope always includes non-empty `finish.content.summary` and
`finish.content.text`, and
`metadata.generative_diagnostics` identifies retries, safe mode, provider and
transport failures, and planner/renderer failures.

Supported deterministic trigger phrases are:

- `write file`, `create file`, `save file`, `update file`, `edit file` -> `write_file`
- `read file`, `open file`, `show file`, `display file`, `view file`, `cat file` -> `read_file`
- `execute python`, `run python`, `python code`, `python script` -> `execute_python`
- `run command`, `execute command`, `shell command`, `run shell`, `execute shell` -> `execute_shell`
- `run tests`, `pytest`, `run the test suite`, `test this` -> `run_tests`

The phrase selects the operation only; paths, file content, commands, and Python code must
still be supplied through validated `vps_parameters`.

## MADE V7 API V1 server

The thin FastAPI adapters are in `src/server/api_v1/` and `src/server/api_v7/`. The V7
application preserves the V1 routes while exposing standalone deterministic, task, public,
generative, and REPL routes under `/api/v7`. V7 behavior does not dispatch through V1 providers.
The compatibility `/api/v1` routes remain available for existing clients.

Run it from an installed checkout with:

```text
made-api
```

or:

```text
python -m server.api_v1
```

The adapter does not create task state or identifiers and does not mutate the runtime while
projecting state. Canonical requests are ordered as `schema_version`, `envelope_id`, `task`,
`mode`, and `metadata`; unknown top-level and metadata fields are rejected.

Generative canonical `/api/v7/generative/run` is isolated from the V1 provider composition. Deployments
can disable that surface at the process boundary before exposing it; malformed requests always
return a structured V7 error envelope and never fall back to task execution.

Canonical generative responses expose the deterministic NL fields `summary`, `reasoning`,
`steps`, and `constraints`, structured `generator`, `assembler`, `evaluator`, `refiner`,
`doctor`, `safe_doctor`, and `convergence` results, conditional planner/VPS metadata, trace
markers (`vps_executed`, `nl_rendered`, `prepared`), status, and failure.

The legacy `--task-id` CLI form and compatibility `/run` route preserve `metadata`, `task_id`,
`result`, and `trace`. The canonical generative `/generative/run` route is feature-gated;
the deterministic `/task/run` route remains the compatibility implementation.

## Phase 10 projections

The read-only `/api/v1/status`, `/api/v1/diagnostics`, `/api/v1/settings`, and `/api/v1/planner`
endpoints expose strict projection envelopes. `POST /api/v1/run` also returns deterministic
completion metadata and a canonical trace hash. Projection adapters inspect only public runtime
history and metadata; they do not call runtime mutators or expose memory snapshots, full traces,
file paths, environment variables, or planner internals.

Health is `healthy` with no recent errors, `degraded` when recent errors exist, and `error` when
the measured latency exceeds the fixed 250 ms threshold. Settings are read-only and no dynamic
configuration reload endpoint is provided.

## V7 sealed boundary

The V7 event loop appends deterministic `metadata.finalization_v7` metadata and a final
`finalization` trace entry after memory completion. MintV7 canonical fields and hashes,
NLBridge provenance, orchestration metadata, VPS projections, and Memory V7 snapshots remain
frozen and are not rewritten by finalization.
