# Deterministic network experiments

Run these commands from the repository root. The simulator uses temporary SQLite databases and no sockets. Every simulated identity is derived from public test inputs. Never deploy these keys.

```powershell
uv run --locked python -m simulator simulator/acceptance.json
uv run --locked python -m simulator simulator/acceptance.json --trace
uv run --locked pytest -q tests/test_simulator.py
```

## Allocation experiments

Run the [allocation example](allocation.json) with either policy. The --policy switch overrides an existing adaptive configuration. The trace logs proposals separately from prepare results, deliveries and receipts.

```powershell
uv run --locked python -m simulator simulator/allocation.json --policy greedy --trace
uv run --locked python -m simulator simulator/allocation.json --policy pard --trace
```

The default allocation is explicit. Set allocation to equal to divide the sum of grants among the same nodes. For weighted, also supply a weights object with one nonnegative integer per node. The simulator constructs a fresh genesis before opening any ledger. Use initial_grants in the output to verify the split.

For adaptation, provide adaptive with policy greedy or pard. Optional alpha_percent defaults to 50 and max_age to 20 ticks. The priorities and buffers maps default to one and zero per node. A link can override cost with a nonnegative integer, otherwise latency determines cost. Include demand in the link's drop array to block demand observations independently. See [policy definitions and assumptions](../docs/allocation.md).

## Reading the acceptance trace

| Virtual tick | Action or condition |
|---|---|
| 1–2 | All directed links disabled. A requests five units individually, B three and C four. The fifth at A fails. All probes drop. |
| 3–4 | Restore connectivity, duplicate B to A traffic and drop return receipts. B prepares its last available unit. |
| 5–10 | A accepts the same certificate twice with one credit. B cannot spend it again. The sender still lacks the receipt. |
| 11–12 | Stop A and B, dispose their SQLite connections and reopen their durable files. |
| 13–28 | Clear faults and schedule three rounds. Retry outstanding exports and request missing signed ranges. |

Each output identifies virtual time, the number of invariant checks including initialization, final authoritative balances, in-transit quantity, pending acknowledgement IDs and whether online projections agree. With --trace, send, scheduled, drop, drop_in_flight and deliver records show the network history alongside commands and responses. A dropped receipt does not put an accepted unit back in transit.

## Scenario format

Copy [acceptance.json](acceptance.json) and edit its seed, grants, connected flag and actions. Each grant is an initial unit count for one node. Their sum is the capacity of the single resource seat. The default topology is fully connected. Each action has a nonnegative integer at and an op. Equal ticks run in insertion order. The input trace is enqueued before any generated packet.

| op | Fields and behavior |
|---|---|
| reserve | node, key, amount (default 1) |
| commit, cancel | node, key, reservation (prior reserve key on that node or an explicit ID) |
| prepare | node, peer, key, amount. Delivery starts at the next round for that node. |
| advertise | Optional node. Close the current demand window for one or all online senders and schedule demand reports through the network. |
| rebalance | node and unique decision key. One donor ranks eligible peers using delivered reports. Allow one decision per donor per tick. Schedule a later round for delivery. |
| round | Optional node. Active participants retry pending exports and probe all other members. Include enough rounds to deliver all pages after healing. |
| crash, restart | node. While offline, commands and arriving messages are dropped. Already sent messages may reach live recipients. |
| link | node, peer, link. Replace one directed profile. Change both directions for a symmetric partition. Schedule repeated changes for flapping. |

A link profile defaults to enabled, latency 1, jitter 0, loss 0, duplicate 0, reorder 0 and an empty drop array. Probabilities are in [0,1]. Jitter adds a uniform integer from zero through the configured jitter. Reordering adds a random delay of 1 through twice latency plus jitter plus one. Duplication schedules one extra copy with independent timing. The drop array can name probe, summary, fetch, batch, certificate or receipt. Loss is sampled at send. The delivery check also enforces current connectivity, selective drops and receiver availability. A disabled link that heals before arrival allows a previously scheduled message through.

## Pause, step, resume and replay

```python
from pathlib import Path
from simulator.engine import Simulation
from simulator.network import Scenario

scenario = Scenario.model_validate_json(Path("simulator/acceptance.json").read_bytes())
with Simulation(scenario) as sim:
    sim.step()  # Process one action while paused
    sim.resume()
    sim.run(until=10)
    sim.pause()
    print(sim.cut.in_transit, sim.nodes["B"].transfers.pending())
    sim.resume()
    sim.run()
    with sim.replay() as again:
        again.resume()
        again.run()
        assert again.result() == sim.result()
```

Replay starts with fresh files and the original scenario. Use the same locked environment and seed. A virtual tick has no fixed wall-clock duration. A simulated crash stops a node between atomic operations. The separate [process tests](../tests/test_nodes.py) terminate OS processes. The observer checks authoritative rows after each step, using the last durable state of stopped nodes. It never supplies rights or routing information. Live nodes cannot see this complete cut.
