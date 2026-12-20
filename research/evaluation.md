# Phase 11 · Paired admission results

**PARD showed no consistent admission advantage over greedy adaptive escrow.** Its mean was slightly lower on two schedules, and every paired admission interval included zero. On the isolated schedule all 12 paired outcomes tied. These results concern eight indivisible reservations per three-node trace with 12 seats. They do not measure production throughput.

## What was compared

The [design](experimental_methodology.md#phase-11-design) crosses 12 seeds, three fixed network schedules and six policies, for 216 observations. A complete second execution reproduced all 193 raw files byte for byte. It contributes no extra statistical weight. Both executions used the same locked environment. The four escrow policies use the production protocol in virtual time. The two controls are in-memory models.

### Mean units admitted per trace

| Schedule | Central B0 | Equal B2 | Weighted B3 | Greedy B4 | PARD B5 |
|---|---:|---:|---:|---:|---:|
| Connected | 11.92 | 10.17 | 10.08 | 9.67 | 9.50 |
| Intermittent | 11.42 | 9.25 | 9.67 | 9.08 | 8.83 |
| Isolated to tick 15 | 10.75 | 9.25 | 9.67 | 9.25 | 9.25 |

B0 admitted the most units on average. Coordinator placement matters. A, the coordinator, received three of the eight offers locally. Under extended isolation only four of eight requests produced observed B0 outcomes on average. Each escrow policy returned seven outcomes, with one request offered to offline B. Admission counts include authoritative decisions even when the caller misses a reply.

### Within-seed differences

Each difference subtracts B4 from B5. Intervals are percentile bounds from 10,000 paired bootstrap draws. Counts compare units across seeds. Messages are logical send attempts. Fairness uses each node's admitted share of its own offered demand.

| Schedule | Mean units and 95% interval | More / tied / fewer | Mean fairness difference | Mean message difference |
|---|---:|---:|---:|---:|
| Connected | −0.17 [−0.58, +0.17] | 1 / 9 / 2 | −0.074 | −2.67 |
| Intermittent | −0.25 [−0.67, +0.17] | 1 / 8 / 3 | −0.066 | −1.42 |
| Isolated to tick 15 | 0.00 [0.00, 0.00] | 0 / 12 / 0 | 0.000 | 0.00 |

PARD sent fewer messages on average on the first two schedules and also had lower mean fairness. Mean request acceptance ratios tied between the two adaptive policies on all three schedules. The number of admitted units can differ despite tied request counts because requests vary in size. On the isolated schedule the single demand advertisement and allocation decision occurred before healing. Neither adaptive policy moved any rights, and both matched equal escrow on admissions.

### A trace explaining one loss

On intermittent seed 1106, A and C each reserved three units at tick 1. Both rejected further requests at tick 4. At tick 7 greedy proposed three units from B to A, while PARD proposed three from B to C. At tick 11 A requested two units and C requested one. C already had one spare unit. Greedy satisfied both requests. Under PARD, A had one unit and rejected the two-unit request. Final admissions were 10 versus 8. This particular allocation choice now has a [regression test](../tests/test_study.py). It is a diagnostic example selected after inspecting results.

### Safety and recovery

All 144 escrow observations converged by tick 45. Across 16,542 simulator checks the runs recorded no conservation violation. They ended with zero duplicate effects, unresolved receipts, pending units or replication lag. On intermittent links the mean recovery times from tick 15 were 13.25 ticks for PARD and 12.67 for greedy. The marker includes subsequent demand. It is unsuitable for estimating wall-clock restart latency.

**B1 is intentionally unsafe.** It exceeded capacity on 36 of 36 traces by as many as 12 units. Its results remain in the exports for fault detection and are excluded from throughput comparisons.

A separate three-container regression repeated duplicate delivery, lost receipts, forced process termination and recovery. Both killed processes restarted and all three projections agreed. Its real process behavior is separate from the simulated admission estimates.

## Limits and reproduction

The workload has fixed timing, one donor decision, fixed priorities, small capacity and concentrated demand. Results cannot isolate the individual contributions of forecasting, priority and network reliability. The intervals reflect demand variation within each schedule. Twelve seed pairs, fixed outages and exploratory contrasts do not establish an overall ranking or a probability of protocol failure. No tuning was performed on these results.

Use the [root commands](../README.md#phase-11-evaluation) to generate new raw bundles, paired differences, metric summaries and the standalone HTML report. The [metric guide](../docs/benchmarking.md) defines denominators, latency coverage and missing values. Local output paths and regression checks are in the [status log](../IMPLEMENTATION_STATUS.md).
