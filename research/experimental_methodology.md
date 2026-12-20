# Experimental design

## Phase 8 paired protocol

Use [the paired workload](../benchmarks/paired.json) to exercise the [measurement definitions](../docs/benchmarking.md). Seeds 17 and 42 vary two request sizes while retaining the same fault schedule. Each seed has one immutable offered trace across all six policies. Compare outcomes within seed. The included runs are an implementation check with two small traces. They do not estimate a population effect or confidence interval.

The benchmark denominator includes offline offers. In particular the offer at B during its crash reduces acceptance and local availability even though the simulator's online decision counter does not see it. No workload request repeats a key. Compare latency together with completed requests. An absent response changes completion coverage and cannot be assigned a zero-duration observation. The B1 control demonstrates excess obligations. Its admitted units and fairness are unsafe and unsuitable as evidence of useful throughput.

## Phase 11 design

The [study generator](study.py) uses seeds 1101 through 1112. For each seed it samples eight positive request sizes independently with replacement from the discrete uniform sets below. The generator fixes demand before executing any policy. Each schedule uses the same ordered requests, coordinator A, capacity 12, weights 5/2/5, donor buffer 1 at B, priority 3 at C and horizon 45. In the fault schedules, the B offer at tick 13 is counted even though B is offline. The connected schedule keeps this offer and B is online.

| Ticks | Destinations | Request size choices |
|---|---|---|
| 1 | A, C | 2–4 |
| 4 | A, C | 2–5 |
| 11 | A, C | 1–3 |
| 13 | B | 1–2 |
| 16 | B | 1–3 |

Connected removes all fault actions. Intermittent uses the Phase 8 link schedule including full isolation until tick 3, duplicated traffic, receipt drops and a B crash at tick 12. Isolated keeps every link disabled through tick 14 with the same crash. Both fault schedules restore links and restart B at tick 15. Recovery uses tick 15 as a common marker, including on the connected schedule where it measures subsequent catch-up. The fixed schedules are scenarios, not samples of independent outages.

The primary comparison is admitted units per trace for PARD minus greedy adaptive escrow. Also inspect differences against the other safe baselines, fairness, message attempts and acceptance ratio. A positive difference in messages means more traffic. Within each schedule, resample the 12 paired differences with replacement 10,000 times, using seed 711 and nearest-rank 2.5th and 97.5th percentiles of the resulting means. Report positive, tied and negative counts. The intervals are exploratory, unadjusted for multiple comparisons and conditional on these demand choices. All ties yield a zero-width empirical interval. No result establishes equivalence or superiority outside the measured workload.

The complete second execution checks determinism. It contributes no additional independent samples. The [analysis](analysis.py) requires identical file names and bytes, complete seed-policy pairs, matching configurations, source and offered trace hashes, matching JSON and CSV metrics, and nonempty escrow sample files. It rejects duplicate effects, capacity violations by safe policies, unresolved escrow runs or a negative control that never overbooks. Failures stop publication and leave raw evidence in place. Descriptive means exclude nulls and include nonmissing and missing counts. See [reproduction commands](../README.md#phase-11-evaluation).

## Measurement boundaries

Pair B0 centralized, B1 intentionally unsafe disconnected, B2 equal static, B3 demand-weighted static, B4 adaptive and B5 PARD on the same saved demand and link fault schedules. Keep policy randomness separate from workload generation. Compare paired differences across independent seeds. Report failures and unfinished convergence runs. Never pool virtual time with wall time.

For each positive-demand node use x_i = fulfilled units / requested units. Exclude zero-demand nodes. Jain fairness is (Σx_i)² / (n Σx_i²). Report undefined if no node requested anything and use zero by convention if all positive-demand nodes received nothing. Report throughput alongside fairness to expose uniformly poor outcomes.

The Phase 7 simulator measures admission at the reservation boundary. Count a well-formed, distinct, online reservation request once on success or rejection for insufficient rights. Count the requested units as fulfilled on admission, including reservations later cancelled. Exclude malformed commands, conflicts, offline attempts and exact retries. A new idempotency key denotes new demand. The demonstration uses a single hand-authored trace with no random faults. It cannot establish which policy performs better on other workloads. For the paired experiments, keep offered demand including offline requests separately and preserve fault schedules independently of policy-generated traffic.
