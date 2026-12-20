"""Virtual metrics sampled at event boundaries, never inferred from wall time."""

import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text

from backend.policies.allocation import fairness
from benchmarks.config import LABELS, Experiment
from benchmarks.controls import Control
from simulator.engine import Simulation
from simulator.network import Action


@dataclass
class Metrics:
    policy: str
    label: str
    unsafe: bool
    offered_requests: int
    requested_units: int
    accepted_requests: int
    acceptance_ratio: float | None
    fulfilled_units: int
    local_availability: float | None
    stranded_capacity: int | None
    invariant_violations: int
    duplicate_effects: int
    messages: int
    p95_latency_ticks: int | None
    completed_requests: int
    fairness: float | None
    overallocated_units: int
    pending_transfer_units: int | None = None
    peak_pending_units: int | None = None
    pending_ack_count: int | None = None
    replication_lag_events: int | None = None
    peak_lag_events: int | None = None
    convergence_ticks: int | None = None
    recovery_ticks: int | None = None
    converged: bool | None = None
    sqlite_bytes: int | None = None
    storage_overhead_bytes: int | None = None
    invariant_checks: int | None = None


def measure(
    config: Experiment,
    policy: str,
    trace: tuple[Action, ...],
    fulfilled: dict[str, int],
    accepted: int,
    local: int,
    messages: int,
    latencies: list[int],
    stranded: int | None,
    violations: int,
    duplicates: int,
) -> Metrics:
    demand = dict.fromkeys(config.weights, 0)
    offered = 0
    for action in trace:
        if action.op == "reserve" and action.node:
            demand[action.node] += action.amount
            offered += 1
    units = sum(fulfilled.values())
    requested = sum(demand.values())
    return Metrics(
        policy=policy,
        label=LABELS[policy],
        unsafe=policy == "B1",
        offered_requests=offered,
        requested_units=requested,
        accepted_requests=accepted,
        acceptance_ratio=accepted / offered if offered else None,
        fulfilled_units=units,
        local_availability=local / offered if offered else None,
        stranded_capacity=min(stranded, requested - units) if stranded is not None else None,
        invariant_violations=violations,
        duplicate_effects=duplicates,
        messages=messages,
        p95_latency_ticks=sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1]
        if latencies
        else None,
        completed_requests=len(latencies),
        fairness=fairness(demand, fulfilled),
        overallocated_units=max(0, units - config.capacity),
    )


def control(config: Experiment, policy: str, trace: tuple[Action, ...]) -> Metrics:
    run = Control(config, trace, policy == "B1")
    run.run()
    return measure(
        config,
        policy,
        trace,
        run.fulfilled,
        sum(run.decisions.values()),
        run.local,
        run.network.messages,
        list(run.completed.values()),
        None if run.unsafe else run.stranded,
        run.violations,
        len(run.effects) - len(set(run.effects)),
    )


def storage(sim: Simulation) -> int:
    return sum(path.stat().st_size for path in Path(sim.directory.name).glob("*/node.sqlite3"))


def duplicates(sim: Simulation) -> int:
    """Inspect authoritative signed effects only, including offline node files."""
    counts: Counter[tuple[str, str]] = Counter()
    for path in Path(sim.directory.name).glob("*/node.sqlite3"):
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            for (raw,) in db.execute("SELECT body FROM local_events"):
                event = json.loads(raw)
                payload = event["payload"]
                identity = payload.get("transfer_id") or payload["reservation_id"]
                counts[event["event_type"], identity] += 1
    return sum(count - 1 for count in counts.values())


class Progress:
    """Track local heads and cached contiguous remote prefixes across simulated crashes."""

    def __init__(self, sim: Simulation):
        self.heads = dict.fromkeys(sim.nodes, 0)
        self.cursors = {n: dict.fromkeys(sim.nodes, 0) for n in sim.nodes}
        self.last_change = 0
        self.caught_up: int | None = 0
        self.peak_lag = 0
        self.lag = 0
        self.peak_pending = 0
        self.series: list[dict[str, int | bool]] = []

    def sample(self, sim: Simulation) -> None:
        old = self.heads.copy()
        for name, node in sim.nodes.items():
            if not node.online:
                continue
            with node.store.snapshot() as (conn, _):
                self.heads[name] = int(
                    conn.execute(
                        text("SELECT COALESCE(MAX(origin_sequence),0) FROM local_events")
                    ).scalar_one()
                )
                for origin, seq in conn.execute(
                    text("SELECT origin,MAX(sequence) FROM evidence GROUP BY origin")
                ):
                    self.cursors[name][origin] = seq
        now = sim.clock.now
        if old != self.heads:
            self.last_change = now
            self.caught_up = None
        self.lag = sum(
            self.heads[o] - seq
            for n, row in self.cursors.items()
            for o, seq in row.items()
            if n != o
        )
        self.peak_lag = max(self.peak_lag, self.lag)
        self.peak_pending = max(self.peak_pending, sim.cut.in_transit)
        healthy = all(n.online for n in sim.nodes.values()) and not self.lag
        if not healthy:
            self.caught_up = None
        elif self.caught_up is None:
            self.caught_up = now
        self.series.append(
            dict(
                tick=now,
                lag=self.lag,
                pending=sim.cut.in_transit,
                recovered=healthy and len(sim.cut.prepared) == len(sim.cut.acknowledged),
            )
        )


def escrow(
    config: Experiment, seed: int, policy: str, trace: tuple[Action, ...]
) -> tuple[Metrics, list[dict[str, int | bool]]]:
    with Simulation(config.scenario(seed, policy, trace)) as sim:
        initial_size = storage(sim)
        progress = Progress(sim)
        progress.sample(sim)
        while sim.clock.queue and sim.clock.queue[0].at <= config.horizon:
            tick = sim.clock.queue[0].at
            while sim.clock.queue and sim.clock.queue[0].at == tick:
                action = sim.clock.queue[0].item
                if isinstance(action, Action) and action.op == "crash":
                    # Capture same-tick writes before their SQLite handles close.
                    progress.sample(sim)
                sim.step()
                progress.peak_pending = max(progress.peak_pending, sim.cut.in_transit)
            progress.sample(sim)
        served = {n: d.served for n, d in sim.demand.items()}
        local = sum(len(d.counted) for d in sim.demand.values())
        reserved = sum(sim.observer.balances[n].reserved for n in sim.nodes)
        if reserved != sum(served.values()):
            raise RuntimeError("authoritative reservations differ from measured admissions")
        requests = set(
            (e["node"], e["key"])
            for e in sim.network.trace
            if e["event"] == "result"
            and isinstance(e["result"], dict)
            and "reservation_id" in e["result"]
        )
        offered = {(a.node, a.key): a.at for a in trace if a.op == "reserve"}
        latencies = []
        for event in sim.network.trace:
            if event["event"] == "result":
                request = (str(event["node"]), str(event["key"]))
                if request in offered:
                    latencies.append(int(str(event["at"])) - offered[request])
        if len(latencies) != local:
            raise RuntimeError("unmatched reservation timing")
        messages = sum(e["event"] == "send" for e in sim.network.trace)
        metrics = measure(
            config,
            policy,
            trace,
            served,
            len(requests),
            local,
            messages,
            latencies,
            sum(b.available for b in sim.cut.balances),
            0,
            duplicates(sim),
        )
        metrics.pending_transfer_units = sim.cut.in_transit
        metrics.peak_pending_units = progress.peak_pending
        metrics.pending_ack_count = len(sim.cut.prepared) - len(sim.cut.acknowledged)
        metrics.replication_lag_events = progress.lag
        metrics.peak_lag_events = progress.peak_lag
        metrics.converged = sim.converged()
        if metrics.converged and progress.caught_up is not None:
            metrics.convergence_ticks = progress.caught_up - progress.last_change
            if not metrics.pending_ack_count:
                metrics.recovery_ticks = (
                    max(config.heal_at, progress.caught_up) - config.heal_at
                )
        metrics.sqlite_bytes = storage(sim)
        metrics.storage_overhead_bytes = metrics.sqlite_bytes - initial_size
        metrics.invariant_checks = sim.observer.checks
        return metrics, progress.series
