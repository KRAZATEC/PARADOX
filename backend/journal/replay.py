"""Deterministic reconstruction from a causally closed prefix of signed history."""

import heapq
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter

from backend.domain import Balance, Lifecycle, Preparation, Reservation, Value
from backend.journal.validation import Event, InvalidProof, Verifier, require


class Projection(Value):
    balances: tuple[Balance, ...]
    reservations: tuple[Reservation, ...]
    prepared: tuple[Preparation, ...]
    accepted: dict[str, str]
    acknowledged: dict[str, str]
    in_transit: int
    sequences: dict[str, int]
    order: tuple[str, ...]


class Replay:
    def __init__(self, verifier: Verifier):
        self.verifier = verifier
        self.balances = {
            n.node_id: Balance(node_id=n.node_id, available=n.amount, reserved=0, consumed=0)
            for n in sorted(verifier.genesis.nodes, key=lambda n: n.node_id)
        }
        self.sequences = {node: 0 for node in self.balances}
        self.reservations: dict[str, Reservation] = {}
        self.prepared: dict[str, Preparation] = {}
        self.accepted: dict[str, str] = {}
        self.acknowledged: dict[str, str] = {}
        self.seen: dict[str, Event] = {}
        self.invalid: dict[str, str] = {}
        self.waiting: dict[str, list[str]] = {}

    def apply(self, e: Event) -> None:
        self.verifier.check_links(e, self.seen)
        origin = e.origin_node_id
        require(self.sequences[origin] + 1 == e.origin_sequence)
        b = self.balances[origin]
        a, r, c = b.available, b.reserved, b.consumed
        x = int(e.payload["amount"])
        op = e.event_type
        if op in ("reserve", "commit", "cancel"):
            rid = str(e.payload["reservation_id"])
            if op == "reserve":
                require(a >= x and rid not in self.reservations)
                a -= x
                r += x
                state = Lifecycle.OPEN
            else:
                require(self.reservations[rid].state == Lifecycle.OPEN and r >= x)
                r -= x
                if op == "commit":
                    c += x
                    state = Lifecycle.COMMITTED
                else:
                    a += x
                    state = Lifecycle.CANCELLED
            self.reservations[rid] = Reservation(
                reservation_id=rid,
                node_id=origin,
                resource_id=e.resource_id,
                amount=x,
                state=state,
            )
        else:
            tid = str(e.payload["transfer_id"])
            if op == "prepare":
                require(a >= x and tid not in self.prepared)
                a -= x
                self.prepared[tid] = Preparation(
                    transfer_id=tid,
                    sender=origin,
                    destination=str(e.payload["destination"]),
                    amount=x,
                )
            elif op == "accept":
                require(tid in self.prepared and tid not in self.accepted)
                a += x
                self.accepted[tid] = e.event_id
            else:
                require(
                    tid not in self.acknowledged
                    and self.accepted.get(tid) == e.payload["receipt_id"]
                )
                self.acknowledged[tid] = e.event_id
        self.balances[origin] = Balance(node_id=origin, available=a, reserved=r, consumed=c)
        self.sequences[origin] = e.origin_sequence
        self.seen[e.event_id] = e

    def run(self, events: dict[str, Event]) -> None:
        ready: list[tuple[str, int, int, str]] = []
        children: dict[str, list[str]] = defaultdict(list)
        remaining: dict[str, int] = {}

        def enqueue(e: Event) -> None:
            heapq.heappush(
                ready, (e.origin_node_id, e.origin_epoch, e.origin_sequence, e.event_id)
            )

        for eid, e in events.items():
            remaining[eid] = len(e.dependencies)
            if not e.dependencies:
                enqueue(e)
            for parent in e.dependencies:
                children[parent].append(eid)
        while ready:
            eid = heapq.heappop(ready)[-1]
            try:
                self.apply(events[eid])
            except InvalidProof:
                self.invalid[eid] = "invalid_transition_or_chain"
                continue
            for child in children[eid]:
                remaining[child] -= 1
                if not remaining[child]:
                    enqueue(events[child])
        self.waiting = {
            eid: [d for d in events[eid].dependencies if d not in self.seen]
            for eid in sorted(events.keys() - self.seen.keys() - self.invalid.keys())
        }
        # A missing external predecessor can arrive later. A cycle can never become ready.
        while self.waiting:
            try:
                TopologicalSorter(self.waiting).prepare()
                break
            except CycleError as exc:
                for eid in set(exc.args[1]):
                    self.invalid[eid] = "dependency_cycle"
                    del self.waiting[eid]

    def projection(self) -> Projection:
        return Projection(
            balances=tuple(self.balances.values()),
            reservations=tuple(self.reservations.values()),
            prepared=tuple(self.prepared.values()),
            accepted=self.accepted,
            acknowledged=self.acknowledged,
            in_transit=sum(
                t.amount for tid, t in self.prepared.items() if tid not in self.accepted
            ),
            sequences=self.sequences,
            order=tuple(self.seen),
        )
