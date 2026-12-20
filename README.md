[![PARADOX — B sends the same certificate twice. A credits one seat. Both receipts are lost.](docs/assets/paradox.svg)](#play-the-last-seat)

<div align="center">

[![Checks](https://github.com/KRAZATEC/PARADOX/actions/workflows/checks.yml/badge.svg)](https://github.com/KRAZATEC/PARADOX/actions/workflows/checks.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-5de2c4?style=flat-square)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-57dce8?style=flat-square)](docs/sdk.md)
[![TLA+ models](https://img.shields.io/badge/TLA%2B-2_models-b19aff?style=flat-square)](formal/README.md)

**[Play the last seat](#play-the-last-seat)　·　[Run the demo](#try-the-release-candidate)　·　[Open the lab](#local-control-center)　·　[Compare policies](#phase-11-evaluation)　·　[Crash two nodes](#phase-10-crash-and-recovery)**

</div>

# PARADOX

Partition-Aware Resource Allocation and Decentralized Operations eXperiment

Three ticket offices lose contact. Each can sell from its own allocation. When the network returns, one office sends its last seat twice and never hears back. **Can anyone sell that seat again?**

PARADOX lets you run that failure, inspect the signed records, and replay each decision. Each FastAPI node owns its own SQLite ledger and Ed25519 identity. The controller observes the experiment. Local reservations keep working without it.

## Play the last seat

Start with **12 seats**, four per node. All links are down. A gets five one-seat requests, B gets three, and C gets four. Choose an answer, then expand it.

<details>
<summary><b>① All 12 requests succeed. There are 12 seats.</b></summary>

A would need a fifth local right. B still holds one, but A cannot spend it while disconnected. If both spent that right, the cluster could oversell. See the [intentionally unsafe control](benchmarks/controls.py).

</details>

<details>
<summary><b>② Eleven requests succeed. B holds the last seat.</b></summary>

Correct. A rejects its fifth request. The local ledgers now look like this.

| Node | Reserved | Available |
|:---|---:|---:|
| A | 4 | 0 |
| B | 3 | 1 |
| C | 4 | 0 |

**Next move:** heal the network and send B’s spare right to A. [Follow the transfer ↓](#follow-the-transfer)

</details>

<details>
<summary><b>③ Every request blocks until a coordinator responds.</b></summary>

Each node already has authority over its four seats. It can reserve, commit or cancel locally. [Inspect the reservation transaction](backend/reservations/service.py) or [run a standalone node](docs/deployment.md).

</details>

### Follow the transfer

```mermaid
sequenceDiagram
    participant B as B · sender
    participant A as A · recipient
    B->>B: Debit 1 and persist certificate
    B->>A: Certificate T
    A->>A: Credit 1 and persist receipt
    A--xB: Receipt lost
    B->>A: Same certificate T
    A->>A: Find original receipt
    A--xB: Receipt lost again
    Note over B,A: Both processes crash and restart
    B->>A: Retry T from durable outbox
    A-->>B: Original signed receipt
```

<details>
<summary><b>Both receipts vanished. Should B refund itself?</b></summary>

No. A already owns the seat. A timeout tells B nothing about acceptance. Retrying the same certificate lets A return the original receipt without granting another right.

| Checkpoint | Available at B | In transit | Available at A | Awaiting receipt |
|---|---:|---:|---:|---|
| Before transfer | 1 | 0 | 0 | No |
| B prepares | 0 | 1 | 0 | Yes |
| A accepts twice, credits once | 0 | 0 | 1 | Yes |
| B records the receipt | 0 | 0 | 1 | No |

The other eleven seats remain reserved. [Read the invariant](research/mathematical_model.md) · [Inspect the signed transfer](backend/transfers/service.py) · [See the duplicate-credit counterexample](formal/README.md)

</details>

<details>
<summary><b>Can the dashboard claim conservation while A is offline?</b></summary>

No. The display marks incomplete observations **UNKNOWN/STALE**. A cached balance cannot establish a current global total. With complete observations the indicator distinguishes **VERIFIED** from **VIOLATED**. [Inspect the observer](controller/lab.py).

</details>

## Try the release candidate

**1.0.0-rc.1** · [MIT license](LICENSE) · [Python SDK](docs/sdk.md) · [Research report](research/report.md) · [Release guide](docs/release.md) · [Contributing](CONTRIBUTING.md)

Use Git, uv 0.9.2 and Python 3.13. The demo needs no running services. If you already have the source, skip the first two commands.

```sh
git clone https://github.com/KRAZATEC/PARADOX.git
cd PARADOX
uv sync --locked --python 3.13
uv run --locked python -m scripts.demo
```

Expect 11 reserved units, one available at A, zero in transit and a matching replay. Add `--out data/demo.json` to preserve the trace in a new file. For real process termination use the Docker test below. For interactive exploration use the local control center. Keep these research services on a trusted workstation.

## Local control center

[![Five-node control center with a draggable network, live activity, and per-node balances](docs/assets/overview.png)](frontend/README.md)

*Click the screenshot for the operator guide.* This is the separate five-node simulation, seed 707. Run it locally to drag nodes, change links and inspect the resulting messages. Use Node 22.20+, npm 11 and Python 3.13 from the repository root.

```sh
uv sync --locked --python 3.13
npm --prefix frontend ci
npm --prefix frontend run build
uv run --locked python -m controller
```

Open the private loopback URL printed in your terminal. Keep its token private. Stopping the server discards the temporary cluster.

<details>
<summary><b>Mission 1 · Break a link and replay the drop</b></summary>

1. Open **Partition Lab**, select A → B, check **Disconnect** and apply the link.
2. **Queue sync round**, then **Play**. Inspect the timeline for a dropped probe.
3. Choose **Replay snapshot**. Press Home on the slider and use **Next fault** to locate the link change.
4. Restore A → B, queue another round and play it. Check **Reconciliation Explorer**.

[Replay guide](frontend/README.md#replay-debugger) · [Transport implementation](simulator/network.py)

</details>

<details>
<summary><b>Mission 2 · Lose a receipt without losing a seat</b></summary>

1. In **Partition Lab**, set B → A to 100% duplication. Set A → B to drop receipts.
2. In **Transfer Center**, prepare one unit from B to A, queue a sync round and play it.
3. Look for **Accepted · receipt pending**. Check that A gained exactly one unit and the transfer has left transit.
4. Restore both directions. Queue another round and play it until the receipt is recorded.

[Trace the test](tests/test_simulator.py) · [Read the API contract](docs/api_reference.md#rights-transfers)

</details>

<details>
<summary><b>Mission 3 · Compare algorithms on identical demand</b></summary>

Open **Research Lab**, choose seed 17 and capacity 12, then run the comparison. Export CSV or JSON. Repeat with seed 42. Keep B1 separate because it deliberately admits more obligations than the cluster owns. [Explore all six policies](docs/benchmarking.md).

</details>

## Phase 11 evaluation

**Did PARD admit more units than greedy escrow?** In this study the answer depended on the trace. All three 95% paired bootstrap intervals included zero.

| Network | Greedy mean | PARD mean | PARD admitted more / equal / fewer |
|---|---:|---:|---:|
| Connected | 9.67 | 9.50 | 1 / 9 / 2 |
| Intermittent | 9.08 | 8.83 | 1 / 8 / 3 |
| Isolated until tick 15 | 9.25 | 9.25 | 0 / 12 / 0 |

<details>
<summary><b>Investigate seed 1106 · Why did PARD lose two units?</b></summary>

PARD sent three rights to C, which already had enough for the next request. Greedy sent them to A, where the next request needed two units. A could only accept that request in the greedy run. [Inspect the regression](tests/test_study.py) · [Read the full results](research/evaluation.md).

```sh
uv run --locked pytest -q tests/test_study.py -k 1106
```

</details>

<details>
<summary><b>Reproduce the 216-run study and open its offline report</b></summary>

Run the [paired study](research/experimental_methodology.md) twice and compare all raw files before generating the report. Use three new directories. The two runs reuse the same seeds and contribute one observation per policy, seed and network schedule.

```powershell
uv sync --locked --python 3.13
uv run --locked python -m research.study --out data/study-a
uv run --locked python -m research.study --out data/study-b
uv run --locked python -m research.analysis data/study-a data/study-b --out data/study-report
uv run --locked pytest -q tests/test_study.py
```

Open data/study-report/index.html locally. Keep the sibling CSV and JSON files and both raw directories. The [evaluation notes](research/evaluation.md) explain what the measurements support.

</details>

## Phase 10 crash and recovery

From the repository root with Docker Desktop running Linux containers, Compose v2 or later and uv installed, run the [three-node test](docs/deployment.md#docker-crash-experiment).

```powershell
docker build -t paradox-escrow:lab .
uv run --locked python -m integration
```

This provisions a new disposable Compose project, kills two of its processes, verifies recovery and removes its containers and volumes. Inspect the printed result path. To debug simulated steps separately, open Partition Lab in the control center and choose **Replay snapshot**. Profile unchanged snapshots with `uv run --locked python -m controller.profile`.

## Frontend checks

Run the following in PowerShell with Microsoft Edge installed. Playwright starts its own disposable server.

```powershell
uv sync --locked --python 3.13
Push-Location frontend
npm.cmd ci
npm.cmd run lint
npm.cmd test
npm.cmd run build
npm.cmd run e2e
Pop-Location
```

See the [controller guide](controller/README.md) for authentication and failure semantics.

## Command-line experiments

Phase 8 adds [paired B0–B5 experiments](docs/benchmarking.md) and a [multi-transfer safety model](formal/README.md). Each FastAPI node owns its SQLite ledger and Ed25519 identity. Nodes reserve offline, transfer rights through durable signed certificates and synchronize by signed event range.

Run the simulated comparison in a new directory. B1 is an intentionally unsafe control.

```powershell
uv run --locked python -m benchmarks benchmarks/paired.json --out data/paired-example
```

Compare two [allocation policies](docs/allocation.md) in the [deterministic simulator](simulator/README.md) on the same small demand trace.

```powershell
uv run --locked python -m simulator simulator/allocation.json --policy greedy
uv run --locked python -m simulator simulator/allocation.json --policy pard
```

Run the isolation, duplicate delivery, lost receipt and recovery experiment without starting servers.

```powershell
uv run --locked python -m simulator simulator/acceptance.json
```

For real processes, [start the three-node lab](docs/deployment.md), [transfer a unit](docs/api_reference.md#rights-transfers) and [compare replay with local state](docs/api_reference.md#journal). Writes and journal access require a configured token. See [status](IMPLEMENTATION_STATUS.md), [architecture](docs/architecture.md), [protocol](docs/protocol.md) and [phase gates](docs/roadmap.md).

## Reproduce on Windows

Use PowerShell from the repository root with Git, uv, Python 3.11+ and a Java runtime. Tested with uv 0.9.2, CPython 3.13.8 and Java 8u471.

```powershell
uv sync --locked --python 3.13
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy backend simulator benchmarks controller integration research scripts tests
uv run --locked pytest -q
```

## Check the model

Download the pinned TLC jar into the ignored tools directory. The digest records the artifact used for this run.

```powershell
New-Item -ItemType Directory -Force .tools
curl.exe -fLsS https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar -o .tools/tla2tools.jar
if ((Get-FileHash .tools/tla2tools.jar).Hash -ne '936A262061C914694DFD669A543BE24573C45D5AA0FF20A8B96B23D01E050E88') { throw 'Unexpected TLC jar' }
Push-Location formal
java -XX:+UseParallelGC -cp ../.tools/tla2tools.jar tlc2.TLC -workers 1 Escrow
java -XX:+UseParallelGC -cp ../.tools/tla2tools.jar tlc2.TLC -workers 1 MultiEscrow
Pop-Location
```

Read [model bounds](formal/README.md) before interpreting the result. Further guides cover [API](docs/api_reference.md), [deployment](docs/deployment.md), [benchmarks](docs/benchmarking.md) and [experimental design](research/experimental_methodology.md).

## Trust boundary

PARADOX assumes trusted runtimes, an immutable genesis manifest and durable node-local storage. A malicious authorized node, a cloned authority or a database rollback can break those assumptions. The bounded models do not prove the Python implementation correct. Keep the services local. [Threat model](research/threat_model.md) · [Back to the experiment ↑](#play-the-last-seat)
