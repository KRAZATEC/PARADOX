"""Immutable protocol values and pure accounting checks."""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX = 2**63 - 1
Quantity = Annotated[int, Field(ge=0, le=MAX)]
Amount = Annotated[int, Field(gt=0, le=MAX)]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,96}$")]


class Value(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class Grant(Value):
    node_id: Identifier
    public_key: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    amount: Quantity


class Genesis(Value):
    cluster_id: Identifier
    resource_id: Identifier
    capacity: Quantity
    nodes: Annotated[tuple[Grant, ...], Field(min_length=1)]

    @property
    def unallocated(self) -> int:
        return self.capacity - sum(node.amount for node in self.nodes)

    @model_validator(mode="after")
    def validate_registry(self) -> Self:
        if len({n.node_id for n in self.nodes}) != len(self.nodes):
            raise ValueError("duplicate node")
        if len({n.public_key for n in self.nodes}) != len(self.nodes):
            raise ValueError("shared signing identity")
        if self.unallocated < 0:
            raise ValueError("allocation exceeds capacity")
        return self


class Lifecycle(StrEnum):
    OPEN = "open"
    COMMITTED = "committed"
    CANCELLED = "cancelled"


class Reservation(Value):
    reservation_id: Identifier
    node_id: Identifier
    resource_id: Identifier
    amount: Amount
    state: Lifecycle


class Preparation(Value):
    transfer_id: Identifier
    sender: Identifier
    destination: Identifier
    amount: Amount

    @model_validator(mode="after")
    def distinct_endpoints(self) -> Self:
        if self.sender == self.destination:
            raise ValueError("self transfer")
        return self


class Balance(Value):
    node_id: Identifier
    available: Quantity
    reserved: Quantity
    consumed: Quantity

    @property
    def total(self) -> int:
        return self.available + self.reserved + self.consumed


class Verdict(StrEnum):
    UNKNOWN = "UNKNOWN/STALE"
    VERIFIED = "VERIFIED"
    VIOLATED = "VIOLATED"


class Observation(Value):
    """One resource. Coverage and freshness must be attested by the collector."""

    cluster_id: Identifier
    resource_id: Identifier
    balances: tuple[Balance, ...]
    prepared: tuple[Preparation, ...]
    accepted: frozenset[Identifier]
    acknowledged: frozenset[Identifier]
    complete_fresh_cut: bool = False

    @property
    def in_transit(self) -> int:
        return sum(t.amount for t in self.prepared if t.transfer_id not in self.accepted)

    def check(self, genesis: Genesis) -> Verdict:
        if not self.complete_fresh_cut or (
            self.cluster_id != genesis.cluster_id or self.resource_id != genesis.resource_id
        ):
            return Verdict.UNKNOWN
        expected = {n.node_id: n.amount for n in genesis.nodes}
        if len(self.balances) != len(expected) or {b.node_id for b in self.balances} != set(
            expected
        ):
            return Verdict.UNKNOWN
        ids = {t.transfer_id for t in self.prepared}
        if len(ids) != len(self.prepared) or not self.acknowledged <= self.accepted <= ids:
            return Verdict.UNKNOWN
        for t in self.prepared:
            if t.sender not in expected or t.destination not in expected:
                return Verdict.UNKNOWN
            expected[t.sender] -= t.amount
            if t.transfer_id in self.accepted:
                expected[t.destination] += t.amount
        total = genesis.unallocated + sum(b.total for b in self.balances) + self.in_transit
        if total != genesis.capacity or any(
            b.total != expected[b.node_id] for b in self.balances
        ):
            return Verdict.VIOLATED
        return Verdict.VERIFIED
