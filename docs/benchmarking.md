# Paired simulation experiments

From the repository root, choose a new output directory. The runner refuses to overwrite prior results.

```powershell
uv sync --locked --python 3.13
uv run --locked python -m benchmarks benchmarks/paired.json --out data/paired-example
Import-Csv data/paired-example/results.csv | Format-Table run_id,fulfilled_units,invariant_violations,converged
uv run --locked pytest -q tests/test_benchmarks.py
```

## What is compared

| ID | Behavior |
|---|---|
| B0 | One coordinator with Q units. Remote offers and replies traverse a scheduled directed channel. One decision per request key survives crashes. Lost responses can leave an admission unobserved by its client. |
| B1 | **Intentionally unsafe** disconnected control. Every node spends against its own copy of Q without reconciliation. It can promise more than the authorized total. |
| B2 | Independent SQLite nodes with equal static grants. |
| B3 | Independent nodes with weighted largest-remainder grants. Weights are configured before replay. |
| B4 | Equal genesis with greedy adaptive escrow. |
| B5 | Equal genesis with PARD. |

Only B0 and B1 use abstract in-memory controls. B2–B5 execute the [simulator](../simulator/README.md), including the production SQLite transactions, Ed25519 certificates, retry path and anti-entropy. No live service is required. Measurements are virtual, apart from SQLite file sizes. No wall-clock timing is reported.

## Inputs

Copy [paired.json](../benchmarks/paired.json) to change capacity, node weights, coordinator, seeds, priorities, safety buffers, smoothing percentage, maximum report age or actions. Each seed chooses one positive amount per configured request from choices in chronological order. The runner freezes that trace once before iterating policies. Every row for that seed references the same trace hash.

Use unique reservation keys across the experiment, excluding the policy_ prefix. The admission workload allows reserve, link, crash, restart, advertise, rebalance and round. Only adaptive runs act on demand advertisements and rebalance decisions. Selective message drops apply to the specified packet kinds. B0 RPCs use enabled, loss, duplication and latency. B1 sends no packets. For paired runs, vary link profiles by scheduled actions. Fractional loss or duplication, jitter and random reordering are rejected here to keep traffic-dependent random draws out of the fault schedule. The standalone simulator supports those modes.

Set heal_at to the final recovery marker and horizon to the last virtual tick to observe. Actions and deliveries through the horizon are included. Schedule enough rounds to permit recovery. The example partitions all nodes, restores links with lost transfer receipts and duplicate traffic, crashes B, offers demand while it is offline, then restarts B and clears the faults at tick 15.

## Interpreting one row

| Fields | Definition |
|---|---|
| offered_requests, requested_units | All original offers, including offline ones. No automatic resubmission of rejected demand. |
| accepted_requests, acceptance_ratio, fulfilled_units | Distinct successful admission decisions, fraction of offers admitted and their total units. An authoritative decision counts even when a reply is lost. |
| local_availability | Fraction of offers decided without peer communication, including local rejections. B0 can decide locally only at its coordinator. |
| completed_requests, p95_latency_ticks | Count of observed outcomes and nearest-rank 95th percentile of elapsed virtual ticks for those outcomes. Local admission takes zero simulated ticks. Lost replies and offline offers have no latency sample. |
| fairness | Jain index of per-node admitted / offered units. Zero-demand nodes are excluded. Undefined with no demand, zero if all positive demand went unserved. |
| stranded_capacity | End-of-run unused available units capped by unmet offered units. This upper bound does not establish that a rejected indivisible request could have been served. Undefined for B1. |
| pending_transfer_units, peak_pending_units, pending_ack_count | Current and maximum prepared but unaccepted units, and final number of preparations missing a receipt. Check in-transit quantity after each event. |
| invariant_violations, overallocated_units | B1 counts each admission leaving obligations above Q. Excess units are measured at the horizon. Escrow aborts on the first failed authoritative check and records the failure separately. |
| duplicate_effects | Extra applications of one request key in the controls or extra local signed effects with the same operation and reservation or transfer identity across authoritative journals. Duplicate packets alone do not count. |
| messages | Logical send attempts including dropped messages, excluding extra network-generated copies. |
| replication_lag_events, peak_lag_events | Sum over ordered replica/origin pairs of authoritative sequence minus applied remote prefix. Sample after each active tick and immediately before a crash. Offline cursors stay frozen. |
| converged, convergence_ticks | Final agreement of all online projections with clean local checks and no unresolved or quarantined entries. Measure from the final authoritative event to the start of the final uninterrupted online, zero-lag interval. |
| recovery_ticks | Ticks from heal_at to stable catch-up for the final history, including later workload. Requires final convergence and no unacknowledged exports. Zero if already recovered at the marker. |
| sqlite_bytes, storage_overhead_bytes | Final sum of node database file sizes and growth from freshly initialized files. Page reuse can produce zero growth. No memory or filesystem metadata included. |
| invariant_checks | Simulator initialization plus each executed action and packet delivery attempt. |

## Reproduction and failures

For Phase 11 use the [study commands](../README.md#phase-11-evaluation). Each raw directory contains design.json and three benchmark bundles. Join the combined observations by profile, seed and policy. The same run_id appears across schedules. The report directory contains observations, summary and paired tables in CSV and JSON, a standalone index.html and verified.json with file digests, environment and bootstrap settings. Generated data is ignored by Git.

Keep config.json, versions.json, trace-SEED.json, samples-SEED-POLICY.json for escrow policies, results.json and results.csv together. The version record includes Python, SQLite, runtime package versions, platform, lockfile digest and a digest over Python sources in backend, simulator and benchmarks. The Git revision is null before the first commit. Replay with the saved config.json and same locked sources in a new output directory. Trace hashes use canonical compact JSON, independent of file indentation.

Null JSON values and empty CSV cells mark missing or inapplicable measurements. B0 and B1 have no replication, escrow transfer or SQLite observations. An unfinished escrow run retains its lag and outstanding state with unavailable convergence timing. Unexpected failures save failure.json with the failed run ID and completed rows and terminate the command. See [methodology](../research/experimental_methodology.md) before interpreting comparisons.
