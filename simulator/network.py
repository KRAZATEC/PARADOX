"""Virtual time and directed transport. No wall clock or real sockets."""

import heapq
from dataclasses import dataclass, field
from random import Random
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from backend.domain import Amount, Identifier, Quantity, Value
from backend.policies.allocation import Sample, Settings, equal, weighted
from backend.replication.protocol import Packet
from backend.transfers.proof import Proof

Probability = Annotated[float, Field(ge=0, le=1)]
Kind = Literal["probe", "summary", "fetch", "batch", "certificate", "receipt", "demand"]


class Advertisement(Value):
    at: Quantity
    window: Amount
    sample: Sample
    imports: tuple[Identifier, ...]


class Link(Value):
    enabled: bool = True
    latency: Quantity = 1
    jitter: Quantity = 0
    loss: Probability = 0.0
    duplicate: Probability = 0.0
    reorder: Probability = 0.0
    drop: tuple[Kind, ...] = ()
    cost: Quantity | None = None


class Action(Value):
    at: Quantity
    op: Literal[
        "link",
        "crash",
        "restart",
        "round",
        "reserve",
        "commit",
        "cancel",
        "prepare",
        "advertise",
        "rebalance",
    ]
    node: Identifier | None = None
    peer: Identifier | None = None
    key: Identifier | None = None
    amount: int = 1
    reservation: Identifier | None = None
    link: Link | None = None


class Scenario(Value):
    seed: int
    grants: dict[Identifier, Quantity]
    actions: tuple[Action, ...]
    connected: bool = True
    allocation: Literal["explicit", "equal", "weighted"] = "explicit"
    weights: dict[Identifier, Quantity] = Field(default_factory=dict)
    adaptive: Settings | None = None
    priorities: dict[Identifier, Amount] = Field(default_factory=dict)
    buffers: dict[Identifier, Quantity] = Field(default_factory=dict)

    def initial_grants(self) -> dict[str, int]:
        if self.allocation == "equal":
            return equal(sum(self.grants.values()), self.grants)
        if self.allocation == "weighted":
            return weighted(sum(self.grants.values()), self.weights)
        return dict(self.grants)

    @model_validator(mode="after")
    def check(self) -> Self:
        if not self.grants or sum(self.grants.values()) > 2**63 - 1:
            raise ValueError("invalid grants")
        if self.allocation == "weighted" and self.weights.keys() != self.grants.keys():
            raise ValueError("weights must cover all members")
        if self.allocation != "weighted" and self.weights:
            raise ValueError("weights require weighted allocation")
        if not (self.priorities.keys() | self.buffers.keys()) <= self.grants.keys():
            raise ValueError("unknown policy member")
        decisions = set()
        ticks = set()
        for a in self.actions:
            if a.op in ("advertise", "rebalance") and self.adaptive is None:
                raise ValueError("adaptive settings required")
            if a.op == "rebalance":
                if not a.key or (a.node, a.key) in decisions:
                    raise ValueError("each decision requires a unique donor key")
                decisions.add((a.node, a.key))
                if (a.node, a.at) in ticks:
                    raise ValueError("only one decision per donor per tick")
                ticks.add((a.node, a.at))
            if a.op in ("round", "advertise") and a.node is None:
                continue
            if a.node not in self.grants:
                raise ValueError("unknown node")
            if a.op in ("link", "prepare") and a.peer not in self.grants:
                raise ValueError("unknown peer")
            if a.op == "link" and (a.link is None or a.node == a.peer):
                raise ValueError("invalid link")
            if a.op in ("reserve", "commit", "cancel", "prepare") and not a.key:
                raise ValueError("missing command key")
            if a.op in ("commit", "cancel") and not a.reservation:
                raise ValueError("missing reservation reference")
        return self


@dataclass(frozen=True)
class Message:
    source: str
    target: str
    kind: Kind
    body: Proof | Packet | Advertisement
    tid: str = ""


@dataclass(order=True)
class Scheduled:
    at: int
    serial: int
    item: Action | Message = field(compare=False)


class Clock:
    def __init__(self) -> None:
        self.now = 0
        self.queue: list[Scheduled] = []
        self.serial = 0

    def schedule(self, at: int, item: Action | Message) -> None:
        if at < self.now:
            raise ValueError("cannot schedule in the past")
        self.serial += 1
        heapq.heappush(self.queue, Scheduled(at, self.serial, item))

    def pop(self) -> Action | Message:
        event = heapq.heappop(self.queue)
        self.now = event.at
        return event.item


class Network:
    def __init__(self, scenario: Scenario, clock: Clock):
        self.clock = clock
        self.rng = Random(scenario.seed)
        self.links = {
            (a, b): Link(enabled=scenario.connected)
            for a in scenario.grants
            for b in scenario.grants
            if a != b
        }
        self.trace: list[dict[str, object]] = []

    def record(self, event: str, **data: object) -> None:
        self.trace.append(dict(at=self.clock.now, event=event, **data))

    def log(self, event: str, m: Message, **data: object) -> None:
        self.record(event, source=m.source, target=m.target, kind=m.kind, tid=m.tid, **data)

    def send(self, m: Message) -> None:
        link = self.links[m.source, m.target]
        self.log("send", m)
        if not link.enabled or m.kind in link.drop or self.rng.random() < link.loss:
            self.log("drop", m)
            return
        for copy in range(1 + int(self.rng.random() < link.duplicate)):
            delay = link.latency + self.rng.randint(0, link.jitter)
            if self.rng.random() < link.reorder:
                delay += self.rng.randint(1, 2 * link.latency + link.jitter + 1)
            self.clock.schedule(self.clock.now + delay, m)
            self.log("scheduled", m, arrival=self.clock.now + delay, copy=copy)

    def deliverable(self, m: Message, online: bool) -> bool:
        link = self.links[m.source, m.target]
        ok = online and link.enabled and m.kind not in link.drop
        self.log("deliver" if ok else "drop_in_flight", m)
        return ok
