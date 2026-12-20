from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from backend.domain import MAX, Verdict
from backend.policies.allocation import (
    Proposal,
    Route,
    Sample,
    Settings,
    equal,
    fairness,
    forecast,
    plan,
    weighted,
)
from simulator.engine import Simulation
from simulator.network import Action, Link, Scenario

GREEDY = Settings(policy="greedy")
PARD = Settings(policy="pard")
DEMO = Path(__file__).parents[1] / "simulator" / "allocation.json"


def test_static_boundaries() -> None:
    assert equal(2, ["C", "A", "B"]) == {"A": 1, "B": 1, "C": 0}
    assert weighted(7, {"B": 0, "A": 0}) == {"A": 4, "B": 3}
    assert weighted(10, {"A": 1, "B": 2, "C": 3}) == {"A": 2, "B": 3, "C": 5}
    assert weighted(1, {"C": 0, "B": 2, "A": 2}) == {"A": 1, "B": 0, "C": 0}
    assert weighted(MAX, {"A": MAX, "B": MAX - 1}) == {"A": 2**62, "B": 2**62 - 1}
    assert equal(0, ["A"]) == {"A": 0}
    with pytest.raises(ValueError):
        equal(2, ["A", "A"])
    with pytest.raises(ValueError):
        weighted(1, {})
    with pytest.raises(ValidationError):
        weighted(2, {"A": -1})
    with pytest.raises(ValidationError):
        equal(True, ["A"])


@given(st.integers(0, MAX), st.lists(st.integers(0, MAX), min_size=1, max_size=12))
def test_apportionment(total: int, weights: list[int]) -> None:
    demand = {str(i): w for i, w in enumerate(weights)}
    flat = equal(total, demand)
    grants = weighted(total, demand)
    assert sum(flat.values()) == sum(grants.values()) == total
    assert max(flat.values()) - min(flat.values()) <= 1
    assert grants == weighted(total, dict(reversed(list(demand.items()))))
    for n, g in grants.items():
        assert g >= 0
        if sum(weights):
            assert abs(g * sum(weights) - total * demand[n]) < sum(weights)


def test_fairness() -> None:
    assert fairness({}, {}) is None
    assert fairness({"A": 0}, {"A": 0}) is None
    demand = {"A": 2, "B": 4, "C": 0}
    assert fairness(demand, {"A": 0, "B": 0, "C": 0}) == 0
    assert fairness(demand, {"A": 1, "B": 2, "C": 0}) == 1
    assert fairness(demand, {"A": 0, "B": 1, "C": 0}) == 0.5
    assert fairness(demand, {"A": 2, "B": 2, "C": 0}) == 0.9
    with pytest.raises(ValueError):
        fairness({"A": 0}, {"A": 1})
    with pytest.raises(ValueError):
        fairness({"A": 1}, {"B": 1})


def test_ema_and_donor_protection() -> None:
    source = Sample(node="S", available=10, history=(4, 1), buffer=1, outstanding=2)
    destination = Sample(node="D", available=1, history=(0, 18), incoming=2)
    assert forecast(source, PARD) == Fraction(5, 2)
    assert forecast(source, Settings(policy="pard", alpha_percent=100)) == 1
    edge = Route(source="S", destination="D")
    assert plan(PARD, [source, destination], [edge]) == (
        Proposal(source="S", destination="D", amount=6),
    )
    assert not plan(GREEDY, [source, destination], [edge])
    for blocked in ({"reachable": False}, {"reliability_ppm": 0}):
        assert not plan(PARD, [source, destination], [edge.model_copy(update=blocked)])
    with pytest.raises(ValidationError):
        Settings(policy="pard", alpha_percent=0)


def test_priority_cost_reliability_and_ties() -> None:
    samples = [
        Sample(node="S", available=3),
        Sample(node="A", available=0, outstanding=5),
        Sample(node="B", available=0, outstanding=4, priority=2),
    ]
    a = Route(source="S", destination="A")
    b = Route(source="S", destination="B")
    assert plan(GREEDY, samples, [a, b])[0].destination == "A"
    assert plan(PARD, samples, [a, b])[0].destination == "B"
    for change in ({"cost": 1}, {"reliability_ppm": 500000}):
        assert plan(PARD, samples, [a, b.model_copy(update=change)])[0].destination == "A"
    tied = b.model_copy(update={"reliability_ppm": 625000})
    expected = plan(PARD, samples, [a, tied])
    assert expected[0].destination == "A"
    assert plan(PARD, reversed(samples), [tied, a]) == expected


@given(st.integers(0, 100), st.integers(0, 100), st.integers(0, 100), st.integers(0, 100))
def test_multi_donor_limits(a: int, b: int, c: int, d: int) -> None:
    samples = [
        Sample(node="A", available=a, buffer=1),
        Sample(node="B", available=b, buffer=2),
        Sample(node="C", available=0, outstanding=c),
        Sample(node="D", available=0, outstanding=d),
    ]
    edges = [Route(source=x, destination=y) for x in "AB" for y in "CD"]
    for policy in (PARD, GREEDY):
        moves = plan(policy, samples, edges)
        assert moves == plan(policy, reversed(samples), reversed(edges))
        assert sum(m.amount for m in moves) == min(max(a - 1, 0) + max(b - 2, 0), c + d)
        for sample in samples:
            assert sum(m.amount for m in moves if m.source == sample.node) <= max(
                0, sample.available - sample.buffer
            )
            assert (
                sum(m.amount for m in moves if m.destination == sample.node)
                <= sample.outstanding
            )


def test_static_genesis() -> None:
    for name, weights, expected in [
        ("equal", {}, [3, 3, 2]),
        ("weighted", {"A": 1, "B": 2, "C": 5}, [1, 2, 5]),
    ]:
        scenario = Scenario.model_validate(
            dict(
                seed=0,
                grants={"A": 8, "B": 0, "C": 0},
                allocation=name,
                weights=weights,
                actions=(),
            )
        )
        with Simulation(scenario) as sim:
            assert [b.available for b in sim.cut.balances] == expected
            assert sim.result()["fairness"] is None
            assert not sim.cut.prepared


@pytest.mark.parametrize(
    "policy,expected", [(GREEDY, {"A": 4, "C": 1}), (PARD, {"A": 2, "C": 3})]
)
def test_signed_execution(policy: Settings, expected: dict[str, int]) -> None:
    scenario = Scenario.model_validate_json(DEMO.read_bytes()).model_copy(
        update={"adaptive": policy}
    )
    with Simulation(scenario) as sim:
        sim.resume()
        sim.run(5)
        assert {t.destination: t.amount for t in sim.cut.prepared} == expected
        assert sim.cut.in_transit == 5 and not sim.cut.accepted
        assert [b.available for b in sim.cut.balances] == [0, 1, 0]
        assert all(
            sim.nodes["B"].transfers.certificate(t.transfer_id).events for t in sim.cut.prepared
        )
        sim.run()
        assert sim.converged() and sim.cut.in_transit == 0
        assert (
            len(sim.cut.acknowledged) == 2
            and sim.cut.check(sim.observer.genesis) == Verdict.VERIFIED
        )
        assert sim.result()["requested"] == {"A": 7, "B": 0, "C": 7}
        assert sim.result()["fairness"] == (0.98 if policy == PARD else 0.8)
        with sim.replay() as second:
            second.resume()
            second.run()
            assert sim.result() == second.result()


def experiment(*actions: Action, settings: Settings = GREEDY) -> Scenario:
    return Scenario(
        seed=7,
        grants={"A": 0, "B": 6},
        adaptive=settings,
        actions=(
            Action(at=0, op="reserve", node="A", key="x", amount=2),
            Action(at=0, op="reserve", node="A", key="x", amount=2),
            Action(at=0, op="reserve", node="A", key="x", amount=3),
            Action(at=0, op="reserve", node="A", key="bad", amount=-1),
            *actions,
        ),
    )


AD = Action(at=2, op="advertise", node="A")
DECIDE = Action(at=5, op="rebalance", node="B", key="one")


@pytest.mark.parametrize(
    "fault",
    [
        Action(at=1, op="link", node="A", peer="B", link=Link(enabled=False)),
        Action(at=1, op="link", node="A", peer="B", link=Link(drop=("demand",))),
        Action(at=4, op="link", node="B", peer="A", link=Link(drop=("certificate",))),
        Action(at=4, op="link", node="B", peer="A", link=Link(loss=1.0)),
    ],
)
def test_partition_and_duplicate_demand(fault: Action) -> None:
    with Simulation(experiment(fault, AD, DECIDE)) as sim:
        sim.resume()
        sim.run()
        assert sim.result()["requested"] == {"A": 2, "B": 0}
        assert not sim.cut.prepared and sim.result()["fairness"] == 0


def test_stale_and_reordered_reports() -> None:
    for scenario in [
        experiment(AD, DECIDE, settings=Settings(policy="pard", max_age=1)),
        experiment(
            Action(at=1, op="link", node="A", peer="B", link=Link(latency=5)),
            AD,
            Action(at=3, op="link", node="A", peer="B", link=Link()),
            Action(at=4, op="advertise", node="A"),
            Action(at=8, op="rebalance", node="B", key="r"),
        ),
    ]:
        with Simulation(scenario) as sim:
            sim.resume()
            sim.run()
            assert not sim.cut.prepared


def test_no_duplicate_export_on_old_report() -> None:
    with Simulation(
        experiment(
            AD,
            DECIDE,
            Action(at=6, op="rebalance", node="B", key="two"),
            Action(at=7, op="round"),
            Action(at=11, op="rebalance", node="B", key="three"),
        )
    ) as sim:
        sim.resume()
        sim.run()
        assert len(sim.cut.prepared) == len(sim.cut.acknowledged) == 1
        assert sim.cut.balances[0].available == 2


def test_intervening_reservation_revalidates_proposal() -> None:
    with Simulation(
        experiment(AD, DECIDE, Action(at=5, op="reserve", node="B", key="race", amount=6))
    ) as sim:
        sim.resume()
        sim.run()
        assert not sim.cut.prepared and sim.cut.balances[1].reserved == 6
        assert any(e["event"] == "decision" and e["proposals"] for e in sim.network.trace)
