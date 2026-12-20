# Escrow smoke model

## Phase 8 multi-identity check

[MultiEscrow.tla](MultiEscrow.tla) adds two distinct reservation identities (one each at A and B), two transfer identities (A to B and B to C), and per-transfer certificates, credits, receipts and acknowledgements. The [safe configuration](MultiEscrow.cfg) gives A two units and B and C zero. B must first accept rights to reserve or forward them. An outstanding acknowledgement at A does not prevent B from forwarding a received right. All three processes can stop or recover independently. One shared connectivity switch controls delivery. Dropped messages leave durable records intact. Retaining packets permits repeated delivery.

Run the [README commands](../README.md) from PowerShell for both safe configurations. TLC 2.19 generated 89,081 states in the refined check, with 12,480 distinct states, depth 21 and none left on the queue. It found no violation of Once, Conservation, Nonnegative, NoReuse or LegalHistory. The original Escrow run generated 37,121 states with 6,144 distinct states and depth 17.

### Deliberately unsafe negative control

[DuplicateCredit.cfg](DuplicateCredit.cfg) turns off duplicate suppression in the model only. Run this check separately. Expect an invariant failure and TLC exit code 12.

```powershell
Push-Location formal
java -XX:+UseParallelGC -cp ../.tools/tla2tools.jar tlc2.TLC -workers 1 -config DuplicateCredit.cfg MultiEscrow
$controlExit = $LASTEXITCODE
Pop-Location
if ($controlExit -ne 12) { throw "Expected duplicate-credit counterexample" }
```

TLC reported Once at state 5 after generating 263 states, 100 distinct. The shortest witness from this run follows. No reservation, crash or partition was needed.

| State | Action | Available A, B, C | Credits for ab | Unaccepted units |
|---|---|---|---:|---:|
| 1 | Init | 2, 0, 0 | 0 | 0 |
| 2 | Prepare ab | 1, 0, 0 | 0 | 1 |
| 3 | Send ab | 1, 0, 0 | 0 | 1 |
| 4 | Accept ab | 1, 1, 0 | 1 | 0 |
| 5 | Accept ab again | 1, 2, 0 | 2 | 0 |

The extra credit raises holdings to three despite capacity two. This intentional mutation is independent of the B1 benchmark baseline. Neither safe model proves correctness of Python, signed encodings, SQLite crash behavior or convergence. They check safety within the documented finite identities, unit quantities and connectivity abstractions.

## Original single-transfer check

Run the [root instructions](../README.md) from PowerShell. Escrow.cfg selects three nodes with one unit each, U = 0, one single-unit reservation ID per node and one single-unit A to B transfer ID. Sender and receiver share one switchable link. C performs local actions. Each node can crash and restart independently. Durable actions are indivisible. A packet set permits repeated delivery and nondeterministic loss. Retrying a certificate regenerates a lost receipt.

Busy represents one reserved or consumed unit. Conservation moves the acceptance count to the right side of the equation. Once bounds credit and orders acknowledgement. NoReuse checks the sender's remaining holdings. Lifecycle checks attribution and LegalHistory restricts successive reservation states.

This is a safety check. It abstracts away signatures, storage internals, concurrent transfers, multiple reservation IDs per node and replication. No fairness or eventual progress is asserted. Exhausting this graph does not prove Python correctness.

Phase 6 leaves the authoritative transition relation unchanged. Probe, summary, range request, batch and replay steps stutter with respect to the escrow variables. Link and process transitions still abstract connectivity and availability. The model checks neither the simulator schedule nor anti-entropy convergence. Those behaviors have separate executable tests.

Phase 7 policy observations and proposals also leave escrow variables unchanged. A selected export must use Prepare. The existing bounded initial state is the equal allocation of three units. TLC does not check alternative apportionments, policy rankings or fairness. Python property tests cover the integer allocation bounds.
