# Allocation policies

The [policy module](../backend/policies/allocation.py) takes validated values and returns grants or proposals. It has no access to node storage. The [simulator](../simulator/README.md) supplies observations, executes the decisions and measures admission. Live FastAPI nodes continue to accept explicit transfer commands. No live optimizer runs in the background.

## Before genesis

- **Equal** assigns floor(Q/n) units to every member. Give each of the first Q mod n nodes in ascending ID order one more unit.
- **Demand-weighted** computes each exact integer quota and remainder from Q times historical demand divided by total demand. Give leftover units to the largest remainders, breaking ties by ascending ID. With no demand use equal allocation. A zero weight gets no grant when other weights are positive.

For Q = 10 and weights A = 1, B = 2, C = 3, equal produces (4, 3, 3) and weighted produces (2, 3, 5). Neither policy can modify an existing manifest.

```python
from backend.policies.allocation import equal, weighted

weights = {"A": 1, "B": 2, "C": 3}
assert equal(10, weights) == {"A": 4, "B": 3, "C": 3}
assert weighted(10, weights) == {"A": 2, "B": 3, "C": 5}
```

## Adaptive decision rules

The pure planner accepts per-node samples and directed routes. A simulation decision uses one donor, its local available balance and reports delivered from potential recipients. Each proposal contains a source, destination and positive integer amount.

| Input | Interpretation |
|---|---|
| Available | Locally spendable units, excluding reserved and consumed units |
| Outstanding | Units denied for insufficient rights in the reported window. This is a demand estimate. There is no queue that automatically retries a failed reservation. |
| History | Units requested per completed window in chronological order, including zero windows |
| Incoming | Units already prepared by this donor and absent from the recipient's reported import IDs |
| Buffer | Extra units the donor aims to retain after covering local demand |
| Priority | Positive integer receiver weight |
| Reliability | Configured forward delivery probability rounded down to parts per million |
| Cost | Explicit nonnegative link cost, defaulting to base latency |

Each advertise action closes a window and transmits its sample and accepted transfer IDs through the same virtual network as certificates. Duplicate and older window numbers cannot replace a newer report. Ignore reports older than max_age ticks. A donor uses current denied units when its active window contains demand, otherwise the last completed window. A simulated crash clears received reports. Experiment counters and closed demand history survive. Demand reports are simulator-only telemetry, separate from signed authoritative events.

A blocked forward link, blocked certificate or zero reliability excludes a route. A missing return receipt can delay acknowledgement after successful credit. The donor uses reported imports to avoid treating accepted transfers as future demand coverage twice. A destination crash is only observed indirectly through stale or missing reports and failed delivery.

**Greedy adaptive escrow** sets the target to outstanding demand. It ranks feasible edges by remaining receiver deficit.

**Partition-Aware Adaptive Rights Distribution (PARD)** uses an exponential moving average. Start at the first observed window, or zero without samples. For each following window d, update f to αd + (1 − α)f. The default α is 0.50. Use exact fractions and round up only the final forecast. Set the target to the larger of outstanding demand and the rounded forecast, since both signals can include the same requests.

Both policies compute surplus as max(0, available − target − buffer) and deficit as max(0, target − available − incoming). PARD ranks each eligible edge by

    remaining deficit × destination priority × reliability / (1 + cost)

Choose the highest rank, then the largest remaining donor surplus, then ascending source and destination IDs. Move the smaller of surplus and deficit in the plan, subtract that quantity from both and repeat. Incoming units cannot fund a new export. This heuristic does not guarantee an optimal flow or maximize fairness.

Each proposal becomes a separate prepare command at the decision tick, after already queued actions at that tick. Its idempotency key derives from the decision key and endpoint pair. The writer checks current rights again. A later round sends the signed certificate. Stale observations and independent donors can overestimate a recipient's need. Buffers are planning preferences, not guaranteed reservations.

## Admission and fairness

For each node with positive demand, divide admitted units by requested units. Jain's index is the squared sum of these ratios divided by their sum of squares times the number of contributing nodes. No demand returns JSON null. All-zero service with positive demand returns zero. Equal positive ratios give one. See the [measurement rules](../research/experimental_methodology.md) for retries and cancellation.

## Reproduce a decision

```powershell
uv run --locked python -m simulator simulator/allocation.json --policy greedy --trace
uv run --locked python -m simulator simulator/allocation.json --policy pard --trace
uv run --locked pytest -q tests/test_policies.py
```

The [example](../simulator/allocation.json) gives A, B and C initial grants of 1, 6 and 1. A and C use their first units and then request four and three more. B keeps a buffer of one. Greedy serves the larger deficit first. PARD gives C priority three. A later request for three units at C succeeds only if its entire amount is available.

| Policy | B to A | B to C | Admitted A | Admitted C | Total requested | Jain index |
|---|---:|---:|---:|---:|---:|---:|
| Greedy | 4 | 1 | 3 | 1 | 14 | 0.80 |
| PARD | 2 | 3 | 3 | 4 | 14 | 0.98 |

These results describe seed 707 and this specific trace. B had zero demand and is excluded from the index. No wall-clock performance comparison is implied.
