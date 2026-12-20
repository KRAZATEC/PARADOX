# PARADOX · Resource conservation under partitions

**Research report · 1.0.0-rc.1**

## Abstract

Three independent nodes admitted eleven of twelve one-unit requests while isolated, then moved the remaining right despite duplicated delivery and lost receipts. Separate runs exercised simulated faults and actual container termination. In a broader three-node admission study, all 144 escrow runs conserved capacity at every checked transition and converged by the observation horizon. Partition-aware adaptive rights distribution (PARD) showed no consistent admission advantage over greedy escrow. The evidence supports the tested implementation under its declared assumptions. The study cannot establish a general performance ranking.

## Question and design

Can a disconnected authority admit local requests without spending another node's allocation? What does redistribution buy when demand changes? The [system](../docs/architecture.md) gives every authority a trusted immutable genesis allocation, Ed25519 identity, transactional SQLite ledger and append-only signed event sequence. The controller observes simulated authorities and injects faults. It cannot authorize local spending.

For capacity Q, unallocated rights U, available A, reserved R, consumed C and unaccepted transfers P, the accounting identity is

```text
U + Σᵢ(Aᵢ + Rᵢ + Cᵢ) + P = Q
```

### Why the transitions preserve capacity

The initial grants and unallocated remainder sum to Q. A positive reservation subtracts the same amount from available rights that it adds to reserved rights. Commit moves the amount to consumed rights. Cancellation restores it to available rights. Preparing a transfer debits the sender before making a certificate deliverable. Accepting that certificate at its sole destination exchanges the corresponding in-transit amount for local availability. An acknowledgement changes only retry metadata.

Under serialized local transactions and durable unique IDs, retrying a committed request or importing the same transfer again cannot repeat its effect. Replicas hold observations and do not add spendable rights. A timeout creates no refund. This argument assumes the [protocol rules](protocol_specification.md) are enforced. Durable storage loss, rollback and malicious authorized runtimes are outside the [threat model](threat_model.md). Signatures alone do not enforce conservation.

Partitioned nodes can exhaust local rights while capacity remains elsewhere. Delivery retries and anti-entropy require eventual connectivity and functioning peers to converge. A controller lacking a fresh complete observation reports unknown. This is a safety and availability trade-off, with no bounded recovery guarantee.

## Evidence

### Bounded state exploration

The [formal models](../formal/README.md) explored 6,144 and 12,480 distinct states without safety counterexamples in the checked configurations. An intentionally broken duplicate-credit configuration violates at-most-once credit at state five. These finite abstractions do not prove the Python implementation. The negative control checks that the model can expose this specific defect.

### Recovery experiment

The [replay demo](../docs/release.md#demo-checkpoints) rejects the fifth request at A, then moves B's spare right to A. Two certificate deliveries create one credit. While B awaits a receipt, P is already zero. B cannot spend the right again. Restarting the endpoints and synchronizing produces consistent projections. The fixed run checks 104 cuts, including initialization.

The [Docker experiment](../docs/deployment.md#docker-crash-experiment) used independent Uvicorn services and persistent volumes. Both endpoints exited with code 137 after SIGKILL. The sender recovered its durable export and obtained the acknowledgement. Each of the 15 quiescent samples balanced. Transport faults were injected in the HTTP channel. No complete cut was observed during process downtime.

### Controlled policy comparison

The [evaluation](evaluation.md) covers 12 paired seeds, three fixed network schedules and six policies. The [methodology](experimental_methodology.md) defines the workload and resampling. The Phase 11 repeat matched all 193 raw files. It added no independent samples. All 144 escrow cases converged by tick 45, with 16,542 checks and no recorded duplicate effects. The intentionally unsafe disconnected baseline exceeded capacity on all 36 traces.

| Network | Greedy units | PARD units | Paired PARD minus greedy, 95% bootstrap interval |
|---|---:|---:|---:|
| Connected | 9.67 | 9.50 | −0.17 [−0.58, +0.17] |
| Intermittent | 9.08 | 8.83 | −0.25 [−0.67, +0.17] |
| Isolated through tick 14 | 9.25 | 9.25 | 0.00 [0.00, 0.00] |

PARD used fewer messages on average on the first two schedules and had lower mean Jain fairness. On intermittent seed 1106 it allocated three units to C, which already held enough for its next request. A then rejected a two-unit request. Greedy sent the units to A and admitted both requests. Under prolonged isolation, no adaptive transfers occurred during the decision window. Tied admissions in that setting provide little information about the relative quality of the optimizers.

## Interpretation and limits

Escrow preserved the tested safety property while leaving some demand unsatisfied. The centralized control admitted more units on average but returned fewer observed outcomes during faults. The measured policy differences depend on coordinator placement, one redistribution decision, fixed priorities and indivisible requests. The bootstrap intervals capture only variation over these demand draws. They do not quantify deployment risk. Simulated ticks cannot estimate real throughput.

A useful follow-up would vary decision cadence, demand persistence, request granularity and donor connectivity independently, reserving unseen workloads for evaluation. Comparing these factors would help distinguish a forecasting error from a missed redistribution opportunity.

## Reproduction

Follow the [release checks](../docs/release.md), [study commands](../README.md#phase-11-evaluation) and [formal guide](../formal/README.md). The archive contains the study generator and analysis. Raw outputs stay outside source control. Version and source fingerprints change between releases. Compare repeats within a single checkout. The measured study above is from Phase 11. Phase 12 adds packaging and the client without changing the allocation or ledger rules.
