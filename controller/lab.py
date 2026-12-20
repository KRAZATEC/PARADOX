"""Serialized access to one ephemeral experiment. No controller ledger."""

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text

from backend.domain import Verdict
from backend.journal.service import Report
from backend.policies.allocation import Settings
from controller.replay import Tape
from simulator.engine import Simulation, Violation
from simulator.network import Action, Link, Scenario

NAMES = "ABCDE"


class Control(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal[
        "play",
        "pause",
        "step",
        "round",
        "advertise",
        "rebalance",
        "reserve",
        "commit",
        "cancel",
        "prepare",
        "crash",
        "restart",
        "link",
    ]
    node: Literal["A", "B", "C", "D", "E"] = "A"
    peer: Literal["A", "B", "C", "D", "E"] = "B"
    amount: int = Field(default=1, ge=1, le=1000000)
    reservation: str | None = Field(
        default=None, min_length=1, max_length=64, pattern="^[a-zA-Z0-9_-]+$"
    )
    link: Link | None = None

    @field_validator("link", mode="before")
    @classmethod
    def decode_profile(cls, value: object) -> object:
        # HTTP parses JSON arrays as lists before the strict domain boundary.
        if isinstance(value, dict) and isinstance(value.get("drop"), list):
            return {**value, "drop": tuple(value["drop"])}
        return value


def experiment() -> Simulation:
    actions = []
    for i, n in enumerate(NAMES):
        actions.extend(
            [
                Action(
                    at=i * 3, op="reserve", node=n, key="sale", amount=[28, 42, 18, 31, 22][i]
                ),
                Action(at=i * 3 + 1, op="commit", node=n, key="sold", reservation="sale"),
                Action(
                    at=i * 3 + 2,
                    op="reserve",
                    node=n,
                    key="hold",
                    amount=[48, 24, 61, 32, 43][i],
                ),
            ]
        )
    actions.extend(
        [
            Action(at=15, op="prepare", node="B", peer="C", amount=20, key="move"),
            Action(at=16, op="round"),
            Action(at=23, op="round"),
            Action(at=30, op="round"),
        ]
    )
    sim = Simulation(
        Scenario(
            seed=707,
            grants=dict.fromkeys(NAMES, 200),
            adaptive=Settings(policy="pard"),
            actions=tuple(actions),
        )
    )
    sim.resume()
    sim.run(until=29)
    sim.pause()
    return sim


class Lab:
    def __init__(self) -> None:
        self.sim = experiment()
        self.tape = Tape()
        self.tape.record(self.sim, None, 0)
        self.failure = False
        self.cache: dict[str, dict[str, Any]] = {}
        self.reports: dict[str, Report] = {}
        self.revisions: dict[str, int] = {}
        self.state = self.snapshot()

    def advance(self) -> None:
        s = self.sim
        item = s.clock.queue[0].item if s.clock.queue else None
        start = len(s.network.trace)
        try:
            if s.step():
                self.tape.record(s, item, start)
        except Violation:
            self.failure = True
        if self.failure or not s.clock.queue:
            s.pause()

    def command(self, c: Control) -> None:
        if self.failure:
            raise ValueError("Experiment halted after invariant failure")
        s = self.sim
        if c.op == "pause":
            s.pause()
        elif c.op == "play":
            if not s.clock.queue:
                self.tape.schedule(s, Action(at=s.clock.now + 1, op="round"))
            s.resume()
        elif c.op == "step":
            s.pause()
            self.advance()
        else:
            if c.op in ("prepare", "link") and c.node == c.peer:
                raise ValueError("Choose different endpoints")
            if c.op == "link" and c.link is None:
                raise ValueError("Missing link profile")
            if c.op in ("commit", "cancel") and not c.reservation:
                raise ValueError("Select a reservation")
            if (
                c.op not in ("link", "restart", "round", "advertise")
                and not s.nodes[c.node].online
            ):
                raise ValueError("Node offline")
            at = s.clock.now
            action = Action(
                at=at,
                op=c.op,
                node=None if c.op in ("round", "advertise") else c.node,
                peer=c.peer,
                key=f"ui_{s.clock.serial + 1}",
                reservation=c.reservation,
                amount=c.amount,
                link=c.link,
            )
            self.tape.schedule(s, action)
            serial = s.clock.serial
            while not self.failure:
                current = s.clock.queue[0].serial
                self.advance()
                if current == serial:
                    break
        self.state = self.snapshot()

    def snapshot(self) -> dict[str, Any]:
        s = self.sim
        nodes = []
        events = []
        for name, node in s.nodes.items():
            if node.online and self.revisions.get(name) != s.revisions[name]:
                with node.store.snapshot() as (conn, b):
                    local = [
                        json.loads(raw)
                        for raw in conn.scalars(
                            text("SELECT body FROM local_events ORDER BY origin_sequence DESC")
                        )
                    ]
                    holds = [
                        dict(row)
                        for row in conn.execute(
                            text(
                                "SELECT reservation_id,amount FROM reservations "
                                "WHERE state='open' ORDER BY reservation_id"
                            )
                        ).mappings()
                    ]
                report = node.replica.journal.replay()
                self.reports[name] = report
                self.revisions[name] = s.revisions[name]
                seen = list(report.projection.order)
                self.cache[name] = dict(**b.model_dump(), holds=holds, local=local, seen=seen)
            info = self.cache[name]
            events.extend(info["local"])
            nodes.append(
                dict(
                    **info,
                    online=node.online,
                    requested=s.demand[name].requested,
                    served=s.demand[name].served,
                    reports=list(s.demand[name].reports),
                )
            )
        complete = all(n.online for n in s.nodes.values())
        verdict = s.cut.check(s.observer.genesis) if complete else Verdict.UNKNOWN
        return dict(
            nodes=nodes,
            events=events,
            verdict=Verdict.VIOLATED if self.failure else verdict,
            capacity=s.observer.genesis.capacity,
            tick=s.clock.now,
            paused=s.paused,
            queued=len(s.clock.queue),
            checks=s.observer.checks,
            transit=s.cut.in_transit,
            converged=complete
            and not self.failure
            and all(
                not r.waiting
                and not r.local_mismatches
                and not r.quarantined
                and r.projection == self.reports["A"].projection
                for r in self.reports.values()
            ),
            seed=s.scenario.seed,
            transfers=[
                dict(
                    **t.model_dump(),
                    accepted=t.transfer_id in s.cut.accepted,
                    acknowledged=t.transfer_id in s.cut.acknowledged,
                )
                for t in s.cut.prepared
            ],
            links=[
                dict(source=a, target=b, **link.model_dump())
                for (a, b), link in s.network.links.items()
            ],
            trace=s.network.trace[-250:],
            serial=len(s.network.trace),
        )
