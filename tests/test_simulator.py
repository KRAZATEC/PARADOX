from pathlib import Path

import pytest
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from backend.domain import Verdict
from backend.replication.protocol import InvalidPacket
from simulator.engine import Simulation, Violation
from simulator.network import Action, Clock, Link, Message, Network, Scenario

ACCEPTANCE = Path(__file__).parents[1] / "simulator" / "acceptance.json"


def scenario(*actions: Action, connected: bool = True) -> Scenario:
    return Scenario(
        seed=991, grants={"A": 4, "B": 4, "C": 4}, actions=actions, connected=connected
    )


def test_acceptance_and_replay() -> None:
    with Simulation(Scenario.model_validate_json(ACCEPTANCE.read_bytes())) as sim:
        sim.run()
        assert sim.clock.now == 0 and sim.paused
        assert sim.step() and sim.paused and sim.cut.balances[0].reserved == 1
        sim.resume()
        sim.run(2)
        assert [b.reserved for b in sim.cut.balances] == [4, 3, 4]
        assert [b.available for b in sim.cut.balances] == [0, 1, 0]
        assert not sim.converged()
        assert not any(e["event"] == "deliver" for e in sim.network.trace)
        sim.run(4)
        assert sim.cut.in_transit == 1 and sim.cut.balances[1].available == 0
        sim.run(10)
        assert (
            sim.cut.in_transit == 0 and len(sim.cut.accepted) == 1 and not sim.cut.acknowledged
        )
        assert sim.cut.balances[0].available == 1
        trace = sim.network.trace
        assert (
            sum(e["event"] == "deliver" and e.get("kind") == "certificate" for e in trace) == 2
        )
        assert sum(e["event"] == "drop" and e.get("kind") == "receipt" for e in trace) == 2
        errors = [
            e["key"] for e in trace if e.get("result") == {"error": "insufficient_rights"}
        ]
        assert errors == ["r4", "reuse"]
        sim.run(11)
        assert not sim.nodes["A"].online and not sim.nodes["B"].online
        sim.pause()
        sim.run()
        assert sim.clock.now == 11
        sim.resume()
        sim.run(12)
        assert sim.nodes["B"].transfers.pending() == list(sim.cut.accepted)
        sim.run()
        assert sim.converged() and sim.cut.acknowledged == sim.cut.accepted
        assert [b.available for b in sim.cut.balances] == [1, 0, 0]
        assert sim.observer.checks == sim.clock.serial + 1
        with sim.replay() as replay:
            replay.resume()
            replay.run()
            assert replay.result() == sim.result()


def test_signed_pages_and_missing_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("backend.replication.protocol.PAGE", 2)
    with Simulation(
        scenario(*(Action(at=i, op="reserve", node="A", key=f"r{i}") for i in range(4)))
    ) as sim:
        sim.resume()
        sim.run()
        a, b, c = (sim.nodes[n].replica for n in "ABC")
        probe = b.probe("A")
        with pytest.raises(InvalidPacket):
            c.respond(probe)
        with pytest.raises(InvalidPacket):
            a.respond(probe.model_copy(update={"signature": "00" * 64}))
        summary = a.respond(probe)
        (request,) = b.requests(summary)
        assert request.sequences == {"A": 1}
        batch = a.respond(request)
        assert len(batch.events) == 2
        with pytest.raises(InvalidPacket):
            b.receive(batch.model_copy(update={"events": batch.events[::-1]}))
        b.journal.ingest(batch.events[1:])
        assert b.respond(c.probe("B")).sequences["A"] == 0
        b.receive(batch)
        b.receive(batch)
        (next_request,) = b.requests(summary)
        assert next_request.sequences == {"A": 3}
        b.receive(a.respond(next_request))
        assert b.requests(summary) == []
        assert b.journal.replay().projection == a.journal.replay().projection
        assert sim.nodes["B"].store.balance().available == 4


def test_in_flight_partition_and_flapping() -> None:
    trace = scenario(
        Action(at=0, op="reserve", node="A", key="hold"),
        Action(at=1, op="link", node="B", peer="A", link=Link(latency=4)),
        Action(at=2, op="round", node="B"),
        Action(at=3, op="link", node="B", peer="A", link=Link(enabled=False)),
        Action(at=8, op="link", node="B", peer="A", link=Link()),
        Action(at=9, op="link", node="B", peer="A", link=Link(loss=1.0)),
        Action(at=10, op="round", node="B"),
        Action(at=12, op="link", node="B", peer="A", link=Link()),
        Action(at=13, op="round", node="B"),
    )
    with Simulation(trace) as sim:
        sim.resume()
        sim.run(11)
        assert any(e["event"] == "drop_in_flight" for e in sim.network.trace)
        assert not sim.nodes["B"].replica.journal.events()
        sim.run()
        assert len(sim.nodes["B"].replica.journal.events()) == 1
        assert not sim.nodes["C"].replica.journal.events()


def test_partial_connectivity_relay() -> None:
    links = [
        Action(at=0, op="link", node=u, peer=v, link=Link())
        for u, v in ("AB", "BA", "BC", "CB")
    ]
    with Simulation(
        scenario(
            *links,
            Action(at=1, op="reserve", node="A", key="x"),
            Action(at=2, op="round"),
            Action(at=8, op="round"),
            connected=False,
        )
    ) as sim:
        sim.resume()
        sim.run(7)
        assert not sim.converged()
        sim.run()
        assert sim.converged()
        assert not any(
            e["event"] == "deliver" and {e["source"], e["target"]} == {"A", "C"}
            for e in sim.network.trace
        )


def test_seeded_jitter_and_reordering() -> None:
    with Simulation(scenario()) as sim:
        clock = Clock()
        net = Network(sim.scenario, clock)
        net.links["A", "B"] = Link(jitter=10, reorder=1.0)
        for i in range(20):
            net.send(Message("A", "B", "probe", sim.nodes["A"].replica.probe("B"), str(i)))
        serials = []
        while clock.queue:
            item = clock.pop()
            assert isinstance(item, Message)
            serials.append(int(item.tid))
        assert sorted(serials) == list(range(20)) and serials != sorted(serials)


def test_detects_corrupt_accounting() -> None:
    with Simulation(scenario(Action(at=1, op="reserve", node="A", key="r"))) as sim:
        with sim.nodes["A"].store.engine.begin() as conn:
            conn.exec_driver_sql("UPDATE balance SET available=9")
        with pytest.raises(Violation):
            sim.step()


class FaultMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.sim = Simulation(scenario())

    def execute(self, a: Action) -> None:
        self.sim.clock.schedule(a.at, a)
        self.sim.resume()
        self.sim.run(a.at)

    @rule(
        node=st.sampled_from(list("ABC")),
        op=st.sampled_from(["reserve", "prepare", "commit", "cancel"]),
        amount=st.integers(-1, 6),
        key=st.sampled_from(["x", "y", "z"]),
    )
    def command(self, node: str, op: str, amount: int, key: str) -> None:
        self.execute(
            Action.model_validate(
                dict(
                    at=self.sim.clock.now + 1,
                    node=node,
                    op=op,
                    peer={"A": "B", "B": "C", "C": "A"}[node],
                    amount=amount,
                    key=key,
                    reservation="x",
                )
            )
        )

    @rule(node=st.sampled_from(list("ABC")), up=st.booleans())
    def availability(self, node: str, up: bool) -> None:
        self.execute(
            Action(at=self.sim.clock.now + 1, op="restart" if up else "crash", node=node)
        )

    @rule(enabled=st.booleans())
    def flap(self, enabled: bool) -> None:
        self.execute(
            Action(
                at=self.sim.clock.now + 1,
                op="link",
                node="A",
                peer="B",
                link=Link(enabled=enabled, loss=0.25, duplicate=0.25, jitter=2),
            )
        )

    @rule()
    def exchange(self) -> None:
        self.execute(Action(at=self.sim.clock.now + 1, op="round"))

    @invariant()
    def safe(self) -> None:
        assert self.sim.cut.check(self.sim.observer.genesis) == Verdict.VERIFIED

    def teardown(self) -> None:
        self.sim.close()


TestRandomFaults = FaultMachine.TestCase
TestRandomFaults.settings = settings(max_examples=8, stateful_step_count=12, deadline=None)
