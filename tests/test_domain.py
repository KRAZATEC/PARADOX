from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from backend.domain import MAX, Balance, Genesis, Grant, Observation, Preparation, Verdict


def grant(name: str, amount: int, key: str) -> Grant:
    return Grant(node_id=name, public_key=key * 64, amount=amount)


def manifest(*nodes: Grant, capacity: int = 12) -> Genesis:
    return Genesis(cluster_id="lab", resource_id="seat", capacity=capacity, nodes=nodes)


def balance(node: str, a: int, r: int = 0, c: int = 0) -> Balance:
    return Balance(node_id=node, available=a, reserved=r, consumed=c)


GENESIS = manifest(grant("A", 4, "a"), grant("B", 4, "b"), grant("C", 4, "c"))
MOVE = Preparation(transfer_id="t", sender="B", destination="A", amount=1)
EMPTY: frozenset[str] = frozenset()
DONE = frozenset({"t"})


def observe(
    *balances: Balance,
    prepared: tuple[Preparation, ...] = (),
    accepted: frozenset[str] = EMPTY,
    acknowledged: frozenset[str] = EMPTY,
    fresh: bool = True,
) -> Observation:
    return Observation(
        cluster_id="lab",
        resource_id="seat",
        balances=balances,
        prepared=prepared,
        accepted=accepted,
        acknowledged=acknowledged,
        complete_fresh_cut=fresh,
    )


@pytest.mark.parametrize("invalid", [-1, True, 1.0, "4", MAX + 1, None])
def test_strict_quantity(invalid: Any) -> None:
    with pytest.raises(ValidationError):
        balance("A", invalid)


@pytest.mark.parametrize(
    "nodes",
    [
        (),
        (grant("A", 13, "a"),),
        (grant("A", 2, "a"), grant("A", 1, "b")),
        (grant("A", 2, "a"), grant("B", 1, "a")),
    ],
)
def test_bad_registry(nodes: tuple[Grant, ...]) -> None:
    with pytest.raises(ValidationError):
        manifest(*nodes)


def test_frozen_genesis() -> None:
    with pytest.raises(ValidationError):
        GENESIS.nodes[0].amount = 10  # type: ignore[misc]  # Exercise runtime immutability.


@pytest.mark.parametrize(("destination", "amount"), [("B", 1), ("A", 0), ("A", -1)])
def test_bad_transfer(destination: str, amount: int) -> None:
    with pytest.raises(ValidationError):
        Preparation(transfer_id="t", sender="B", destination=destination, amount=amount)


def test_accounting_snapshots_only() -> None:
    a, b, c = balance("A", 0, 4), balance("B", 1, 3), balance("C", 0, 4)
    assert observe(a, b, c).check(GENESIS) == Verdict.VERIFIED
    debited = balance("B", 0, 3)
    pending = observe(a, debited, c, prepared=(MOVE,))
    assert pending.in_transit == 1
    assert pending.check(GENESIS) == Verdict.VERIFIED
    for ack in (EMPTY, DONE):
        credited = observe(
            balance("A", 1, 4), debited, c, prepared=(MOVE,), accepted=DONE, acknowledged=ack
        )
        assert credited.in_transit == 0
        assert credited.check(GENESIS) == Verdict.VERIFIED
    assert (
        observe(balance("A", 2, 4), debited, c, prepared=(MOVE,), accepted=DONE).check(GENESIS)
        == Verdict.VIOLATED
    )
    assert (
        observe(balance("A", 1, 4), b, c, prepared=(MOVE,), accepted=DONE).check(GENESIS)
        == Verdict.VIOLATED
    )


def test_untrusted_coverage() -> None:
    a, b, c = (balance(n, 4) for n in "ABC")
    for sample in (
        observe(a, b),
        observe(a, b, b),
        observe(a, b, c, fresh=False),
        observe(a, b, c, accepted=DONE),
        observe(a, b, c, acknowledged=DONE),
        observe(a, b, c, prepared=(MOVE, MOVE)),
    ):
        assert sample.check(GENESIS) == Verdict.UNKNOWN


def test_misattribution_even_when_sum_matches() -> None:
    sample = observe(balance("A", 5), balance("B", 3), balance("C", 4))
    assert sample.check(GENESIS) == Verdict.VIOLATED


@given(
    st.integers(0, 10**6), st.integers(0, 10**6), st.integers(0, 10**6), st.integers(0, 10**6)
)
def test_arbitrary_splits(a: int, r: int, c: int, u: int) -> None:
    g = manifest(grant("X", a + r + c, "a"), capacity=a + r + c + u)
    assert g.unallocated == u
    assert observe(balance("X", a, r, c)).check(g) == Verdict.VERIFIED
    assert observe(balance("X", a + 1, r, c)).check(g) == Verdict.VIOLATED
