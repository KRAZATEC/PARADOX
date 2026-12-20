"""Benchmark-only controls. Neither class can open a node ledger."""

import heapq
from dataclasses import dataclass, field
from typing import Literal

from benchmarks.config import Experiment
from simulator.network import Action, Link


@dataclass(frozen=True)
class Remote:
    action: Action
    direction: Literal["request", "response"]


@dataclass(order=True)
class Item:
    at: int
    serial: int
    payload: Action | Remote = field(compare=False)


class Channel:
    """Directed virtual RPC for B0 with the deterministic benchmark link profiles."""

    def __init__(self, trace: tuple[Action, ...]):
        self.queue = [Item(a.at, i, a) for i, a in enumerate(trace)]
        heapq.heapify(self.queue)
        self.serial = len(trace)
        self.links: dict[tuple[str, str], Link] = {}
        self.messages = 0

    def send(self, at: int, src: str, dst: str, packet: Remote) -> None:
        link = self.links.get((src, dst), Link())
        self.messages += 1
        if link.enabled and link.loss == 0:
            for _ in range(1 + int(link.duplicate)):
                self.serial += 1
                heapq.heappush(self.queue, Item(at + link.latency, self.serial, packet))


class Control:
    def __init__(self, config: Experiment, trace: tuple[Action, ...], unsafe: bool):
        self.config = config
        self.network = Channel(trace)
        self.unsafe = unsafe
        self.offline: set[str] = set()
        self.remaining = dict.fromkeys(config.weights, config.capacity)
        self.decisions: dict[str, bool] = {}
        self.effects: list[str] = []
        self.completed: dict[str, int] = {}
        self.fulfilled = dict.fromkeys(config.weights, 0)
        self.violations = 0
        self.stranded = 0
        self.local = 0

    def decide(self, a: Action, owner: str) -> None:
        assert a.key and a.node
        if a.key in self.decisions:
            return
        success = self.remaining[owner] >= a.amount
        self.decisions[a.key] = success
        if success:
            self.effects.append(a.key)
            self.remaining[owner] -= a.amount
            self.fulfilled[a.node] += a.amount
            self.violations += int(sum(self.fulfilled.values()) > self.config.capacity)

    def run(self) -> None:
        coord = self.config.coordinator
        while self.network.queue:
            item = heapq.heappop(self.network.queue)
            if item.at > self.config.horizon:
                break
            p = item.payload
            if isinstance(p, Remote):
                a = p.action
                assert a.node and a.key
                src, dst = (a.node, coord) if p.direction == "request" else (coord, a.node)
                if (
                    dst in self.offline
                    or not self.network.links.get((src, dst), Link()).enabled
                ):
                    continue
                if p.direction == "request":
                    self.decide(a, coord)
                    self.network.send(item.at, coord, src, Remote(a, "response"))
                else:
                    self.completed.setdefault(a.key, item.at - a.at)
                continue
            if p.op == "link":
                assert p.node and p.peer and p.link
                self.network.links[p.node, p.peer] = p.link
            elif p.op == "crash" and p.node:
                self.offline.add(p.node)
            elif p.op == "restart" and p.node:
                self.offline.discard(p.node)
            elif p.op == "reserve":
                assert p.node and p.key
                if p.node in self.offline:
                    continue
                if self.unsafe or p.node == coord:
                    self.local += 1
                    self.decide(p, p.node)
                    self.completed[p.key] = 0
                else:
                    self.network.send(item.at, p.node, coord, Remote(p, "request"))
        if not self.unsafe:
            self.stranded = self.remaining[coord]
