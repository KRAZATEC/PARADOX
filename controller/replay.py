"""Re-execute the interactive prefix in independent temporary stores."""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from backend.journal.local import encode
from simulator.engine import Simulation
from simulator.network import Action, Message

LIMIT = 1000


def frame(sim: Simulation, item: Action | Message | None) -> dict[str, Any]:
    cut = sim.cut
    if item is None:
        label = "Opening state"
    elif isinstance(item, Action):
        label = f"{item.op} {item.node or 'all'}"
    else:
        label = f"{item.kind} {item.source} → {item.target}"
    offline = [n for n, v in sim.nodes.items() if not v.online]
    return dict(
        tick=sim.clock.now,
        label=label,
        queued=len(sim.clock.queue),
        balances=[b.model_dump() for b in cut.balances],
        transit=cut.in_transit,
        offline=offline,
        blocked=[
            a + " → " + b for (a, b), link in sim.network.links.items() if not link.enabled
        ],
        pending=len(cut.prepared) - len(cut.acknowledged),
        checks=sim.observer.checks,
    )


def digest(sim: Simulation, view: dict[str, Any], start: int) -> str:
    state = [view, sim.cut.model_dump(mode="json"), sim.network.trace[start:]]
    return hashlib.sha256(encode(state).encode()).hexdigest()


@dataclass
class Tape:
    expected: list[str] = field(default_factory=list)
    injections: list[tuple[int, Action]] = field(default_factory=list)
    truncated: bool = False

    def schedule(self, sim: Simulation, action: Action) -> None:
        if len(self.expected) <= LIMIT:
            self.injections.append((len(self.expected), action))
        sim.clock.schedule(action.at, action)

    def record(self, sim: Simulation, item: Action | Message | None, start: int) -> None:
        if len(self.expected) > LIMIT:
            self.truncated = True
            return
        self.expected.append(digest(sim, frame(sim, item), start))

    def freeze(self) -> "Tape":
        return Tape(self.expected.copy(), self.injections.copy(), self.truncated)

    def verify(self, create: Callable[[], Simulation]) -> dict[str, Any]:
        frames: list[dict[str, Any]] = []
        index = 0
        with create() as sim:
            for step, expected in enumerate(self.expected):
                item = None
                start = 0
                if step:
                    while index < len(self.injections) and self.injections[index][0] == step:
                        action = self.injections[index][1]
                        sim.clock.schedule(action.at, action)
                        index += 1
                    if not sim.clock.queue:
                        return dict(frames=frames, mismatch=step, truncated=self.truncated)
                    item = sim.clock.queue[0].item
                    start = len(sim.network.trace)
                    sim.step()
                view = frame(sim, item)
                matched = digest(sim, view, start) == expected
                frames.append(
                    dict(
                        **view,
                        matched=matched,
                        records=sim.network.trace[start:] if step else [],
                    )
                )
                if not matched:
                    return dict(frames=frames, mismatch=step, truncated=self.truncated)
        return dict(frames=frames, mismatch=None, truncated=self.truncated)
