# Implementation status

## Phase 12 passed · local release candidate

Prepared local MIT release candidate 1.0.0-rc.1 (Python 1.0.0rc1). Added the [async SDK](docs/sdk.md), [research report](research/report.md), [checked demo and release builder](docs/release.md), contribution guide, changelog, workflow and tests. No protocol or migration changes. This workspace initially had no commits. Verification used disposable local Git repositories seeded with the 139 reviewed files. No external publication or changes to the main repository's Git history.

### Reproduction

Follow the [root checks](README.md), [release commands](docs/release.md#build-and-verify) and [isolated wheel check](docs/sdk.md#verify-an-installed-wheel). Use new output paths. From a clean source root, the focused command is `uv run --locked pytest -q tests/test_release.py tests/test_sdk.py`.

* The demo reached tick 30 with 104 checks, exactly one imported right, eleven reserved units, one available, no in-transit units or unresolved acknowledgements and identical deterministic replay.
* The initial Windows wheel check completed the API calls but a process launcher held a temporary database open. The revised smoke test explicitly shuts down the live server before closing storage. Cleanup and all eight SDK calls passed with isolated imports.
* A first clean rebuild exposed a manifest filter checking ancestor directory names. Restricting the check to relative paths fixed builds under a directory named data. The regression and SDK tests passed, nine total. A fresh local clone reproduced the corrected staging archive and wheel byte for byte before this status update.
* The initial checkout recorded 109 passes and one manifest failure. The corrected clean checkout passed all 111 Python tests in 149.23 s with the existing Starlette HTTPX TestClient deprecation warning. Locked sync, Ruff formatting and lint, strict mypy on 78 files and the two-seed benchmark example passed.
* The clean frontend install, lint, two Vitest tests, production build and three Edge tests passed. The server logged a Windows connection reset at browser teardown. The GitHub Actions workflow has not run on hosted infrastructure.
* Docker recovery passed with real SIGKILL exits and eventual convergence. The local result is data/paradoxba4ecb75a9c5/result.json. Both bounded TLC configurations completed without errors at 6,144 and 12,480 distinct states.

### Distribution limits

The source ZIP includes the monorepo and locked dependency descriptions. The wheel contains the backend, migrations and SDK. Dependencies require installation. The candidate is unsigned and intended for trusted local research. The [Phase 11 evaluation](research/evaluation.md) reports its original workload and limits. Historical measurements have not been relabeled as new release results.

## Phase 11 passed

Implemented the [controlled evaluation](research/evaluation.md), deterministic study generator, repeat verification, paired bootstrap estimates, HTML report, CSV and JSON exports, integrity checks and targeted regressions. No changes to protocol semantics, policy parameters or spending authority.

### Observations

Six policies ran on 12 common demand seeds under three fixed network schedules. Both full executions produced 216 rows each. All 193 raw files matched by SHA-256. The repeat supplied no additional statistical observations. All 144 distinct escrow cases converged, with 16,542 checks, zero conservation violations, zero duplicate effects, no final lag and no outstanding transfers or receipts. B1 intentionally overbooked in 36 of 36 cases.

PARD minus greedy mean admissions were −0.17 units connected, −0.25 intermittent and zero under prolonged isolation. All three paired 95% bootstrap intervals included zero. One intermittent trace, seed 1106, reproduced an allocation to C that left A unable to admit two units. This case is now covered by a test. Timing is simulated. The small workload and fixed network schedules limit generalization.

### Verification and reproduction

Follow the [study, Docker and frontend commands](README.md#phase-11-evaluation) and the [Python and TLC checks](README.md#reproduce-on-windows) with fresh output directories. This run used data/phase11-primary, data/phase11-repeat and data/phase11-final. The ignored archive data/phase11-evidence.zip contains both raw runs, the final report, Docker results and notes. Its 398 entries passed a ZIP integrity check.

* Locked Python sync, Ruff format and lint, strict mypy on 72 source files, npm ci, ESLint and the production build passed.
* Five focused study tests passed in 11.26 s. These check matched demand, uncertainty, regression gates, file drift and seed 1106.
* Final full pytest run passed all 102 tests in 120.44 s with one existing Starlette HTTPX TestClient deprecation warning.
* Two Vitest and three Edge Playwright tests passed. Playwright took 38.7 s. The standalone study report opened in Edge with six tables, working local links and no page overflow at 390 px.
* Both TLC configurations completed without counterexamples, with 6,144 and 12,480 distinct states.
* The Docker crash regression passed with 11 reserved units, one available at A and zero in transit after recovery. The separate run saved data/paradoxf3d2fd0295c0/result.json.

Phase 12 release work has not started.

## Phase 10 passed

Implemented and exercised [Docker process recovery](docs/deployment.md#docker-crash-experiment), [interactive replay](frontend/README.md#replay-debugger), historical allocation changes, fault navigation, clearer topology geometry and per-node observation caching. No spending rules changed.

### Reproduction

Use the [root checks](README.md) for Python, frontend and both bounded models. With Docker Desktop running Linux containers, run the following from the repository root.

```powershell
docker build -t paradox-escrow:lab .
uv run --locked python -m integration
uv run --locked python -m controller.profile
uv run --locked pytest -q tests/test_phase10.py --tb=short
```

### Docker observations

Docker Engine 29.7.2 and Compose 5.4.0 ran three independent services with separate volumes. The final run saved 15 quiescent samples under data/paradox0a44b4fd78a9/result.json. The clean-up removed containers, network, volumes and temporary credentials. The test sampled each successful reservation. A's fifth request and B's attempted reuse were rejected.

| Stage | Available A/B/C | Reserved | In transit |
|---|---|---:|---:|
| Isolated after demand | 0/1/0 | 11 | 0 |
| Transfer held | 0/0/0 | 11 | 1 |
| Duplicate accepted, two receipts dropped | 1/0/0 | 11 | 0 |
| Both endpoints recovered | 1/0/0 | 11 | 0 |

Both endpoint processes exited with code 137 after SIGKILL. The retry preserved transfer identity. All three projections agreed without missing dependencies, quarantine or local mismatches. Partitions and receipt loss were injected at the HTTP transport boundary. The crashes were real. There was no live cut during downtime.

### Measurements and limits

Across 20 paused five-node snapshots per mode, the median wall-clock cost including JSON encoding was 189.81 ms with forced reconstruction and 8.47 ms using cached observations. Both modes produced identical snapshots of 57,830 bytes. This narrow local measurement excludes network delivery and rendering. It is not a throughput estimate. The debugger re-executes the first 1,000 interactive simulator steps in isolated stores. It does not replay OS scheduling or control the Docker experiment.

### Verification

* Locked environment, Ruff format and lint passed. Strict mypy passed on 67 files after adding an explicit frame list annotation.
* Three focused Python tests passed in 35.03 s, including first-mismatch detection and cache equivalence.
* TLC found no counterexample in either bounded configuration, with 6,144 and 12,480 distinct states.
* ESLint, two Vitest tests and the TypeScript production build passed.
* Full pytest passed all 97 tests in 259.93 s. Starlette emitted its existing HTTPX TestClient deprecation warning.
* All three Playwright tests passed in Edge in 1.3 minutes. The operator flow exercised replay, keyboard seeking and jumping to a fault. The Windows test server logged a connection reset after the operator flow. The subsequent benchmark and download checks passed.

Phase 11 experimental evaluation has not started.

## Phase 9 passed

Built the [eleven control center views](frontend/README.md), [authenticated local controller](controller/README.md), WebSocket snapshots and paired research controls. A fixed seed-707 opening workload exercises five node-local stores. The research page runs separate Phase 8 comparisons. No changes to the spending protocol.

Reproduce with the [root commands](README.md#local-control-center) including the Python, frontend and model checks. Run `uv run --locked pytest -q tests/test_controller.py` for the controller alone. Tested with Node 22.20.0, npm 11.21.3, installed Microsoft Edge and Python 3.13.

| Check | Result |
|---|---|
| Locked Python sync | 39 packages audited |
| Ruff format and lint | Passed |
| Strict mypy | Passed on 61 files |
| Full pytest rerun | 94 passed in 223.21 s |
| Controller tests including HTTP drop-list handling | 2 passed in 27.93 s |
| TLC Escrow and MultiEscrow | 6,144 and 12,480 distinct states, queues empty |
| Vitest | 2 passed |
| ESLint and TypeScript | Passed |
| Vite production build | Passed in 16.43 s |
| Playwright in Edge | 3 passed in 24.4 s |

The final Edge run verified rendered graph pixels, overview axe checks, keyboard navigation, stream loss, node crash and recovery, reservations, transfer preparation, directed link changes, journal inspection, 390 px layout and both benchmark downloads. Explicit canvas sizing and a shrinkable fieldset fixed the layout issues. The next gate is Phase 10.

The first controller test left the queue paused after healing. It now resumes before checking the selected transfer. One full run timed out in the existing reservation crash worker. A rerun passed with its timeout unchanged. Starlette warns about the HTTPX TestClient integration. Browser checks uncovered ambiguous unit labels, a zero-height graph and mobile overflow.

### Scope

The observer has access to every online simulator store. The local console does not manage independently running FastAPI processes. Simulation state lasts for one controller process, and the timeline keeps the last 250 records in the browser. Stored benchmark bundles persist under ignored data directories. Tests cover selected keyboard and accessibility flows in Edge. No cross-browser or accessibility certification is claimed.

## Phase 8 passed

Implemented the [paired benchmark runner](docs/benchmarking.md), six policies and controls, JSON and CSV exports, version and source fingerprints, frozen demand and fault traces, escrow time series and explicit failure records. Added the [multi-identity TLA+ model and negative control](formal/README.md).

### Verification

Run the [README quality and TLC checks](README.md), then use fresh directories for the example and its replay. Run the deliberate duplicate-credit check separately using the formal guide.

```powershell
uv run --locked pytest -q tests/test_benchmarks.py
uv run --locked python -m benchmarks benchmarks/paired.json --out data/paired-new
uv run --locked python -m benchmarks data/paired-new/config.json --out data/paired-repeat
```

| Check | Final result |
|---|---|
| Locked environment | 38 packages audited |
| Focused benchmark tests | 6 passed in 8.89 s |
| Full pytest | 92 passed in 132.16 s |
| Ruff format and lint | Passed |
| Strict mypy | Passed on 55 source files |
| TLC Escrow | 37,121 generated, 6,144 distinct, depth 17, no counterexample |
| TLC MultiEscrow | 89,081 generated, 12,480 distinct, depth 21, no counterexample |
| Intentional duplicate credit | Once violated at state 5, exit 12 as expected |
| Reproducibility | SHA-256 matched for all 14 files in phase8-results and phase8-replay |

The first model draft left successor variables unspecified. Explicit packet-drop and crash actions fixed the model. A missing type annotation in the initial export loop was corrected. No safe configuration produced a counterexample in the final runs. The negative control accepted the same transfer twice and raised holdings from two to three. The bounded checks do not prove Python correctness.

### Observed simulated admissions

Each policy saw eight offers per seed against capacity 12. The figures below are units admitted. The generated files are local and ignored by Git under data/phase8-results. The workspace has no Git commit, so versions.json records a null revision and the source and lockfile digests.

| Policy | Seed 17, 22 offered units | Seed 42, 20 offered units |
|---|---:|---:|
| B0 coordinator | 12 | 12 |
| B1 intentionally unsafe | 21 | 19 |
| B2 equal | 9 | 9 |
| B3 weighted | 9 | 10 |
| B4 greedy | 11 | 10 |
| B5 PARD | 12 | 11 |

All eight escrow runs converged with zero duplicate effects, violations, final lag or pending acknowledgements. B1 exceeded capacity by 9 and 7 units respectively. Each B1 run had four admissions leaving total obligations above capacity.

### Limits and next gate

These two small traces test the framework. They cannot establish policy superiority. B0 and B1 are in-memory controls. Only B2–B5 exercise SQLite and signed transfer logic. The workload measures reservation admission with deterministic fault schedules. Timing is virtual. Inapplicable or unfinished measurements are null in JSON and blank in CSV. Phase 9 control-center work has not started.

## Phase 7 passed

Implemented equal and largest-remainder weighted grants before genesis, greedy adaptive escrow, Partition-Aware Adaptive Rights Distribution (PARD) and Jain's index over admission ratios. Simulated demand reports traverse the scheduled network. Adaptive recommendations become independent, idempotent prepare commands. Only the existing signed transfer protocol changes rights. See [decision rules](docs/allocation.md) and [scenario controls](simulator/README.md).

### Verification

Run the [README checks](README.md) for the full gate. Reproduce the focused tests and seed 707 example from the repository root.

```powershell
uv run --locked pytest -q tests/test_policies.py
uv run --locked python -m simulator simulator/allocation.json --policy greedy --trace
uv run --locked python -m simulator simulator/allocation.json --policy pard --trace
```

| Check | Result |
|---|---|
| Locked environment | 38 packages audited |
| Focused policy tests | 16 passed in 3.53 s |
| Full pytest suite | 86 passed in 63.38 s |
| Ruff format and lint | Passed |
| Strict mypy | Passed on 48 source files after adding a missing proposal list annotation |
| TLC on unchanged bounded escrow model | 37,121 generated, 6,144 distinct, no counterexample |

For capacity 10 and weights A=1, B=2, C=3 the static grants were (4,3,3) for equal and (2,3,5) for weighted. Property tests checked quota bounds, conservation and deterministic ordering. The adaptive tests covered stale and reordered reports, blocked routes, retries, safety buffers, intervening reservations, signed execution and deterministic replay. Fairness excludes zero-demand nodes, returns null with no demand and zero for positive demand with no admissions.

| Seed 707 | B to A | B to C | Units admitted | Jain index | Invariant checks |
|---|---:|---:|---:|---:|---:|
| Greedy | 4 | 1 | 4 of 14 | 0.80 | 81 |
| PARD | 2 | 3 | 7 of 14 | 0.98 | 87 |

Both traces converged without pending acknowledgements or rights in transit. The CLI rerun confirmed the documented decisions and totals.

### Limits and next gate

These are simulated results for one hand-authored scenario. They do not establish general performance. The simulator estimates outstanding demand from recent denials and uses configured link characteristics. Independent donors can oversupply a recipient. Live nodes have no automatic policy worker. TLC checks the bounded escrow transitions only. Phase 8 paired benchmarks and formal model refinement have not started.

## Phase 6 passed

Implemented signed per-origin anti-entropy with bounded pages and contiguous progress derived from the validated journal. Configured loopback nodes pull automatically. The discrete-event simulator uses an injected virtual clock, seeded directed links, a stable priority queue and separate temporary SQLite stores. The same replica, reservation, transfer and replay services run in both modes. The simulator supports explicit rounds, pause, resume, step, fresh replay, scheduled crashes, restart, partitions, selective loss, duplication, latency, jitter, reordering and flapping.

### Verification

Run the [README checks](README.md) for the full gate. Use the [simulator guide](simulator/README.md) for controls and the [deployment guide](docs/deployment.md) for real processes. Focused commands from the repository root follow.

```powershell
uv run --locked pytest -q tests/test_simulator.py tests/test_nodes.py
uv run --locked python -m simulator simulator/acceptance.json --trace
```

| Final check | Result |
|---|---|
| Locked environment | 38 packages audited |
| pytest including Hypothesis state machine and live process recovery | 70 passed in 86.27 s |
| Ruff formatting and lint | Passed |
| strict mypy including simulator | Passed on 45 source files |
| TLC on the unchanged bounded safety model | 37,121 generated, 6,144 distinct, no counterexample |
| Independent simulator CLI runs | Identical output with 273 trace entries each |

- Seed 614 ran through virtual tick 30 with 104 successful invariant checks including initialization. With every link disabled, A reserved four and rejected its fifth, B reserved three and C four. B transferred its spare unit to A. Two deliveries and two dropped receipts produced one credit and zero in transit. B could not reuse the debit. Both endpoints restarted, retried and converged with no outstanding acknowledgement. Final available balances were 1, 0, 0 and reserved balances 4, 3, 4.
- The separate Windows process test relayed the original certificate twice through loopback and withheld both replies. It terminated and restarted all three API processes with A and C connected only through B. All projections matched at A=5, B=5, C=4 with no waiting events, quarantined records or local discrepancies.
- Focused tests exercised invalid signatures, small pages, gaps, duplicate batches, in-flight disconnection, partial topology, seeded reordering, corruption detection and randomized actions. The first static run exposed a missing annotation and an overlong SQL string. A deprecated SQLAlchemy call was removed. The first full run had 69 passes and one Windows readiness timeout. Startup now waits for each process independently before launching the next and reports PID, URL and the last connection error on failure. The rerun passed all checks.

### Limits and next gate

Virtual ticks are unrelated to wall time. Simulated crashes occur between atomic operations. Eventual convergence assumes recurring successful pulls, recovered nodes, finite valid histories and connectivity. Transfers still require a direct route. Each range currently scans full replay history. The simulator observer alone has a complete cut. Node reports retain UNKNOWN/STALE. TLC abstracts observation traffic as stuttering and does not establish convergence. Phase 7 allocation policies have not started.

## Phase 5 passed

Revision 004 adds a durable dependency buffer and immutable quarantine records. One verifier checks signed journal entries and transfer proofs. Deterministic replay starts at genesis and rebuilds reservation states, balances, transfers, acceptance and acknowledgement records, per-origin sequences and the quantity in transit for the known history. Authenticated journal endpoints support export, intake, inspection and replay. Journal intake cannot credit a local account.

### Verification

Run the [README PowerShell blocks](README.md) from the repository root for the complete gate. Run `uv run --locked pytest -q tests/test_journal.py tests/test_nodes.py tests/test_transfers.py` for the focused tests. See the [API example](docs/api_reference.md#journal) and [migration guide](docs/deployment.md).

| Final check | Result |
|---|---|
| Locked environment | 38 packages audited |
| pytest including 11 new journal tests | 63 passed in 90.01 s |
| Ruff formatting and lint | Passed |
| strict mypy | Passed on 39 source files |
| TLC on the unchanged bounded model | 37,121 generated, 6,144 distinct, no counterexample |

- Injected shuffled duplicate histories into three independent stores. The serialized reports matched and every reconstructed balance matched its authority. The live HTTP test also compared replay against each local node after the B to A transfer.
- Tested missing causes across restart, concurrent duplicates, transfer proof promotion, invalid transitions, bad hash links, cycles, immutable quarantine, unauthorized intake, corrupted history, local discrepancies and migration of a pending export.
- The first focused journal run had nine passes and two failures. Strict Pydantic validation rejected SQLAlchemy row mappings in the audit reader. Converting each row to a dictionary fixed both tests. All eight deployment and API snippets passed PowerShell syntax checks.

### Limits and next gate

Replay scans and verifies the entire known history. Intake performs this work under the SQLite writer lock. Journal exports, audit queries and batches are unpaginated and intended for the local lab. Conflicting signed histories require operator investigation. Replay reports discrepancies without repairing authoritative records. A matching projection cannot establish freshness, so global_status stays UNKNOWN/STALE. The bounded model does not cover the Python journal or quarantine. Phase 6 anti-entropy and deterministic fault simulation have not started.

## Phase 4 passed

Revision 003 persists exports, verified causal evidence, imports and acknowledgements. Each sender debits and signs before delivery. The recipient credits once and persists a signed receipt in the same transaction. The sender records that receipt without changing balances. An injected transport supports HTTPX loopback delivery and controlled faults. Unacknowledged exports retry on startup and after each scan. There is no refund, timeout cancellation or automatic deletion.

### Verification

Run both [README PowerShell blocks](README.md) for the full gate. For focused reproduction use `uv run --locked pytest -q tests/test_transfers.py tests/test_nodes.py`. The [deployment guide](docs/deployment.md) configures peer routes and the [API guide](docs/api_reference.md) includes a B to A example.

| Final check | Result |
|---|---|
| Locked environment | 38 packages audited |
| pytest including live nodes and crash workers | 52 passed in 48.23 s |
| Ruff formatting and lint | Passed |
| strict mypy | Passed on 33 source files |
| TLC on the unchanged three-node model | 37,121 generated, 6,144 distinct, no counterexample |

- The live HTTP test reserved eleven units across A, B and C. With no route, B prepared its final unit and could no longer reserve it. Restarting B with a route to A automatically delivered the original export. The sender recorded acknowledgement. A held one available unit and eleven remained reserved across the cluster.
- Six child-process exits exercised both sides of SQLite commit for prepare, accept and acknowledge. Reopen and retry produced one debit, one credit and one acknowledgement in every case.
- An injected transport lost a certificate, duplicated delivery and lost the reply. The receiver reserved all its rights before the sender learned acceptance. After reopening both databases the same certificate recovered the original receipt. In-transit quantity was zero after acceptance even while the sender still had a pending export.
- Tests covered concurrent duplicates, a reservation racing a transfer, malformed and forged messages, incorrect destinations, conflicting content, missing causes, reordering and onward transfers. A revision 002 database retained an open reservation, its retry result and signed event through migration.
- Two initial SQL string length warnings were corrected. All seven PowerShell examples parsed. CLI help confirmed the peer option.

### Limits and next gate

Only local loopback peer routes are supported. Full signed ancestry increases message size and exposes prior operations to peers. Retry scans are sequential. Both nodes need writes enabled and eventual connectivity for completion. Process exits do not cover disk loss. TLC abstracts SQLite, cryptography, transport implementation and concurrent transfers. No replicated global projection exists yet. Phase 5 will add general journal quarantine, dependency buffering and deterministic replay. Phase 6 will address anti-entropy and the complete fault simulation scenario. Neither has started.

## Phase 3 passed

Revision 002 adds local reservations, append-only signed events and durable command results. Each command validates and checks its key inside BEGIN IMMEDIATE. Successful commands persist the balance, lifecycle, Ed25519 event and result in the same commit. Terminal commands can only close an open reservation. Valid business rejections are durable. Invalid input consumes no key.

### Verification

Run both [README PowerShell blocks](README.md) for the full gate. For focused reproduction run `uv run --locked pytest -q tests/test_reservations.py tests/test_nodes.py`. See [startup and migration](docs/deployment.md) and [authenticated requests](docs/api_reference.md).

| Final check | Result |
|---|---|
| Locked environment | 38 packages audited |
| pytest including Hypothesis | 39 passed in 31.96 s |
| Ruff formatting and lint | Passed |
| strict mypy | Passed on 28 source files |
| TLC on the unchanged bounded model | 37,121 generated, 6,144 distinct, no counterexample |

- Three live loopback processes with no peer transport reserved 4, 3 and 4 units. A rejected a fifth request. Eleven units were reserved and only B retained a unit. Each local total remained four.
- Twelve concurrent calls produced four reservations with distinct keys or one effect with a shared key. Exactly one of a racing commit and cancel succeeded.
- Separate worker processes exited before SQLite commit and after commit before client delivery for each of reserve, commit and cancel. Reopening and retrying gave one effect in all six cases. An injected result insertion failure produced HTTP 503 with no partial effect.
- Verified original success and rejection replay, changed-key-content conflicts, signed hash links, dependencies, invalid inputs, authentication and generated histories. Clean 001 grants migrated and altered ones were rejected.
- Initial Ruff line length issues were corrected. A deprecated test client produced a warning in an intermediate run. The final HTTP fixtures use HTTPX ASGI transport. PowerShell examples passed syntax parsing.

### Limits and next gate

Write access is disabled unless PARADOX_WRITE_TOKEN is set. The bearer token is node-wide. History and idempotency storage grow without compaction. SQLite and local keys remain trusted. Crash tests cover process exits around commit, excluding disk failure and power loss. The formal model abstracts storage and idempotency. The three-node test covers the reservation prefix only. Real partition injection, peer synchronization, global replay and transfers remain future work. Phase 4 is next and has not started.

## Phase 2 passed

Implemented separate loopback FastAPI processes, Ed25519 key matching, deterministic manifest hashing, explicit initialization and one SQLite file per node. Alembic revision 001 and the local grant commit in one BEGIN IMMEDIATE transaction. Existing bindings are verified without resetting balances.

### Verification

Run the [README PowerShell checks](README.md) for the full suite or `uv run --locked pytest -q tests/test_nodes.py` for Phase 2. The [local lab guide](docs/deployment.md) gives the exact setup, start and observation commands.

| Check | Result |
|---|---|
| Locked environment | 38 packages audited |
| pytest including live processes and rollback injection | 24 passed in 42.34 s |
| Ruff formatting and lint | Passed |
| strict mypy | Passed on 23 source files |
| TLC rerun of unchanged Phase 1 model | 37,121 generated, 6,144 distinct, no counterexample |

The integration test launched three different PIDs with separate database files and observed four available units each. A was terminated and restarted while B and C continued serving. Repeated initialization preserved a test-only balance split. Tests rejected key and identity mismatches, changed peer grants, missing state and duplicate manifest fields. An exception after migration and insertion but before commit rolled back all tables. All four deployment snippets passed PowerShell syntax parsing. The automated process test used temporary paths and dynamic ports.

### Limits and next gate

The operator must authenticate genesis, protect raw private keys and prevent cloning or initializing a second home for the same identity. The read-only API makes no global consistency claim. The injected rollback test uses an exception. It does not simulate disk loss or power failure. TLC does not model SQLite or API startup. There is no signed event history, reservation API or peer communication yet. Phases 3–12 remain unstarted. Next comes transactional reservations, concurrency and idempotency.

## Phase 1 passed

Initial inspection found an empty Windows directory without Git metadata or AGENTS.md. Initialized main and created the monorepo, architecture decisions, [roadmap](docs/roadmap.md), protocol, threat and mathematical specifications. Implemented frozen domain values, registry validation and pure conservation and attribution checks. Added locked Python tooling and an executable three-node TLA+ model.

### Reproduction and results

Run both [PowerShell blocks](README.md) from the repository root. Verified on Windows 11 with uv 0.9.2, Python 3.13.8 and Java 8u471.

| Check | Final result |
|---|---|
| Locked environment | 19 packages audited |
| pytest including Hypothesis | 18 passed in 0.70 s |
| Ruff formatting and lint | Passed |
| strict mypy | Passed, 16 source files |
| TLC 2.19 | 37,121 generated, 6,144 distinct, queue empty, depth 17, no counterexample |
| Local Markdown links | No missing targets found |

Initial TLC attempts failed on module lookup and unassigned initial Booleans. Running inside formal and explicitly assigning those values fixed both. The first pytest collection failed to import backend and Ruff flagged constant setattr. Configured the project import path and used direct assignment in the negative test. All checks passed on rerun.

### Limits and next gate

The [bounded model](formal/README.md) has capacity three, one reservation per node and one possible transfer. It checks safety only. It does not establish Python correctness. Python tests use snapshots, with completeness and freshness supplied by the caller. Public key validation checks format only. There is no operational reservation, signing, storage, simulation, replication, benchmark or UI implementation. The full twelve-unit isolation and restart scenario remains untested.

Phase 1 ended before any node processes were implemented.
