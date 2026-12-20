"""Drive the production protocol using discrete events and isolated SQLite files."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Self

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError
from sqlalchemy import text

from backend.domain import (
    Balance,
    Genesis,
    Grant,
    Observation,
    Preparation,
    Reservation,
    Verdict,
)
from backend.journal.service import Journal
from backend.persistence.sqlite import SQLiteStore
from backend.policies.allocation import fairness
from backend.replication.protocol import Packet, Replica
from backend.reservations.service import Rejection, Reservations
from backend.runtime.identity import Identity
from backend.transfers.proof import Proof
from backend.transfers.service import Transfers
from simulator.demand import Demand, command
from simulator.network import Action, Advertisement, Clock, Message, Network, Scenario


class Violation(RuntimeError):
    """The observer found a discrepancy after a simulated transition."""


class Node:
    def __init__(self, home: Path, identity: Identity):
        self.home = home
        self.identity = identity
        self.online = False
        self.start(True)

    def start(self, init: bool = False) -> None:
        if self.online:
            return
        self.store = SQLiteStore.open(self.home, self.identity, initialize=init)
        self.transfers = Transfers(self.store)
        self.reservations = Reservations(self.store)
        self.replica = Replica(Journal(self.store))
        self.online = True

    def stop(self) -> None:
        if self.online:
            self.store.close()
            self.online = False


class Observer:
    """Test oracle only. Freeze each stopped node's last committed state."""

    def __init__(self, genesis: Genesis):
        self.genesis = genesis
        self.balances: dict[str, Balance] = {}
        self.exports: dict[str, list[Preparation]] = {}
        self.imports: dict[str, set[str]] = {}
        self.acks: dict[str, set[str]] = {}
        self.checks = 0

    def sample(self, name: str, node: Node) -> None:
        with node.store.snapshot() as (conn, balance):
            self.balances[name] = balance
            totals = {
                state: units
                for state, units in conn.execute(
                    text("SELECT state,sum(amount) FROM reservations GROUP BY state")
                )
            }
            if balance.reserved != totals.get("open", 0) or balance.consumed != totals.get(
                "committed", 0
            ):
                raise Violation("reservation totals disagree")
            self.exports[name] = [
                Preparation(transfer_id=tid, sender=name, destination=dest, amount=x)
                for tid, dest, x in conn.execute(
                    text(
                        "SELECT transfer_id,destination,amount FROM exports "
                        "ORDER BY transfer_id"
                    )
                )
            ]
            self.imports[name] = set(conn.scalars(text("SELECT transfer_id FROM imports")))
            self.acks[name] = set(
                conn.scalars(text("SELECT transfer_id FROM acknowledgements"))
            )

    def check(self) -> Observation:
        prepared = tuple(t for group in self.exports.values() for t in group)
        destinations = {t.transfer_id: t.destination for t in prepared}
        for node, ids in self.imports.items():
            if any(destinations.get(t) != node for t in ids):
                raise Violation("wrong import destination")
        cut = Observation(
            cluster_id=self.genesis.cluster_id,
            resource_id=self.genesis.resource_id,
            balances=tuple(self.balances.values()),
            prepared=prepared,
            accepted=frozenset().union(*self.imports.values()),
            acknowledged=frozenset().union(*self.acks.values()),
            complete_fresh_cut=True,
        )
        if cut.check(self.genesis) != Verdict.VERIFIED:
            raise Violation("authoritative conservation or attribution failure")
        self.checks += 1
        return cut


class Simulation:
    def __init__(self, scenario: Scenario, clock: Clock | None = None):
        self.scenario = scenario
        self.clock = clock or Clock()
        self.network = Network(scenario, self.clock)
        self.paused = True
        self.directory = TemporaryDirectory(prefix="paradox-sim-")
        self.nodes: dict[str, Node] = {}
        # Only the target of a protocol transition can change its durable view.
        self.revisions = dict.fromkeys(scenario.grants, 0)
        self.demand = {name: Demand() for name in sorted(scenario.grants)}
        self.initial = scenario.initial_grants()
        self.reservation_ids: dict[tuple[str, str], str] = {}
        # Reproducible public test identities. Never use these as operational keys.
        keys = {
            n: Ed25519PrivateKey.from_private_bytes(
                hashlib.sha256(f"PARADOX-simulation-only/{scenario.seed}/{n}".encode()).digest()
            )
            for n in sorted(scenario.grants)
        }
        grants = tuple(
            Grant(
                node_id=n,
                amount=self.initial[n],
                public_key=k.public_key().public_bytes_raw().hex(),
            )
            for n, k in keys.items()
        )
        genesis = Genesis(
            cluster_id="simulation",
            resource_id="seat",
            capacity=sum(scenario.grants.values()),
            nodes=grants,
        )
        self.observer = Observer(genesis)
        try:
            for index, g in enumerate(grants):
                identity = Identity(genesis, g, keys[g.node_id])
                node = Node(Path(self.directory.name) / str(index), identity)
                self.nodes[g.node_id] = node
                self.observer.sample(g.node_id, node)
            self.cut = self.observer.check()
            for action in scenario.actions:
                self.clock.schedule(action.at, action)
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        for node in self.nodes.values():
            node.stop()
        self.directory.cleanup()

    def replay(self) -> "Simulation":
        return Simulation(self.scenario)

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def run(self, until: int | None = None) -> None:
        while not self.paused and self.clock.queue:
            if until is not None and self.clock.queue[0].at > until:
                break
            self.step()

    def step(self) -> bool:
        if not self.clock.queue:
            return False
        item = self.clock.pop()
        if isinstance(item, Action):
            self._action(item)
            name = item.node
        else:
            name = item.target
            if self.network.deliverable(item, self.nodes[name].online):
                self._deliver(item)
        if name and self.nodes[name].online:
            self.observer.sample(name, self.nodes[name])
            if isinstance(item, Action) or item.kind in ("certificate", "receipt", "batch"):
                self.revisions[name] += 1
        self.cut = self.observer.check()
        return True

    def _send(self, p: Packet) -> None:
        self.network.send(Message(p.sender, p.destination, p.kind, p))

    def _round(self, name: str, node: Node) -> None:
        for tid in node.transfers.pending():
            status = node.transfers.status(tid)
            if status:
                self.network.send(
                    Message(
                        name,
                        status.destination,
                        "certificate",
                        node.transfers.certificate(tid),
                        tid,
                    )
                )
        for peer in self.nodes:
            if peer != name:
                self._send(node.replica.probe(peer))

    def _action(self, a: Action) -> None:
        self.network.record("action", action=a.model_dump(mode="json"))
        if a.op in ("round", "advertise"):
            for name, node in self.nodes.items():
                if node.online and (a.node is None or a.node == name):
                    if a.op == "round":
                        self._round(name, node)
                    else:
                        self.demand[name].advertise(
                            self.scenario, self.network, node.replica.journal
                        )
            return
        assert a.node is not None
        node = self.nodes[a.node]
        if a.op == "link":
            assert a.peer and a.link
            self.network.links[a.node, a.peer] = a.link
        elif a.op == "crash":
            node.stop()
            self.demand[a.node].reports.clear()
        elif a.op == "restart":
            node.start()
        elif not node.online:
            self.network.record("offline", node=a.node)
        elif a.op == "rebalance":
            proposals = self.demand[a.node].decide(
                self.scenario, self.network, node.replica.journal
            )
            self.network.record(
                "decision",
                node=a.node,
                key=a.key,
                proposals=[p.model_dump() for p in proposals],
            )
            for proposal in proposals:
                self.clock.schedule(a.at, command(a, proposal))
        else:
            self._command(a, node)

    def _command(self, a: Action, node: Node) -> None:
        assert a.key and a.node
        result: Reservation | Preparation | Rejection
        try:
            if a.op == "reserve":
                result = node.reservations.reserve("seat", a.amount, a.key)
                self.demand[a.node].observe(a.key, a.amount, result)
                if isinstance(result, Reservation):
                    self.reservation_ids[a.node, a.key] = result.reservation_id
            elif a.op == "prepare":
                assert a.peer
                result = node.transfers.prepare("seat", a.peer, a.amount, a.key)
            else:
                assert a.reservation
                rid = self.reservation_ids.get((a.node, a.reservation), a.reservation)
                finish = (
                    node.reservations.commit if a.op == "commit" else node.reservations.cancel
                )
                result = finish(rid, a.key)
        except ValidationError:
            self.network.record("invalid", node=a.node, key=a.key)
            return
        self.network.record(
            "result", node=a.node, key=a.key, result=result.model_dump(mode="json")
        )

    def _deliver(self, m: Message) -> None:
        node = self.nodes[m.target]
        if isinstance(m.body, Advertisement):
            self.demand[m.target].receive(m.body)
        elif isinstance(m.body, Proof):
            if m.kind == "certificate":
                receipt = node.transfers.accept(m.body)
                self.network.send(Message(m.target, m.source, "receipt", receipt, m.tid))
            else:
                node.transfers.acknowledge(m.tid, m.body)
        elif m.kind == "summary":
            for packet in node.replica.requests(m.body):
                self._send(packet)
        elif m.kind == "batch":
            node.replica.receive(m.body)
        else:
            self._send(node.replica.respond(m.body))

    def converged(self) -> bool:
        if not all(n.online for n in self.nodes.values()):
            return False
        reports = [n.replica.journal.replay() for n in self.nodes.values()]
        return all(
            not r.waiting
            and not r.local_mismatches
            and not r.quarantined
            and r.projection == reports[0].projection
            for r in reports
        )

    def result(self) -> dict[str, object]:
        requested = {n: d.requested for n, d in self.demand.items()}
        served = {n: d.served for n, d in self.demand.items()}
        return dict(
            mode="simulated",
            allocation=self.scenario.allocation,
            initial_grants=self.initial,
            adaptive=self.scenario.adaptive.policy if self.scenario.adaptive else None,
            requested=requested,
            fulfilled=served,
            fairness=fairness(requested, served),
            seed=self.scenario.seed,
            virtual_tick=self.clock.now,
            checks=self.observer.checks,
            balances=[b.model_dump() for b in self.cut.balances],
            in_transit=self.cut.in_transit,
            pending_ack=sorted(
                t.transfer_id
                for t in self.cut.prepared
                if t.transfer_id not in self.cut.acknowledged
            ),
            converged=self.converged(),
            trace=self.network.trace,
        )
