"""Freeze the offered workload before policy-dependent traffic can affect it."""

import hashlib
import random
from typing import Self

from pydantic import Field, model_validator

from backend.domain import Amount, Identifier, Quantity, Value
from backend.journal.local import encode
from backend.policies.allocation import Settings, equal
from simulator.network import Action, Scenario

LABELS = {
    "B0": "centralized coordinator",
    "B1": "INTENTIONALLY UNSAFE disconnected allocation",
    "B2": "equal static escrow",
    "B3": "demand-weighted static escrow",
    "B4": "greedy adaptive escrow",
    "B5": "PARD",
}


class Experiment(Value):
    capacity: Amount
    weights: dict[Identifier, Quantity]
    coordinator: Identifier
    seeds: tuple[int, ...]
    actions: tuple[Action, ...]
    choices: dict[Identifier, tuple[Amount, ...]] = Field(default_factory=dict)
    buffers: dict[Identifier, Quantity] = Field(default_factory=dict)
    priorities: dict[Identifier, Amount] = Field(default_factory=dict)
    alpha_percent: int = 50
    max_age: Quantity = 20
    heal_at: Quantity
    horizon: Amount

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.coordinator not in self.weights or len(self.weights) < 2:
            raise ValueError("choose a coordinator in a cluster with at least two members")
        if not self.seeds or len(self.seeds) != len(set(self.seeds)):
            raise ValueError("provide distinct seeds")
        if self.heal_at > self.horizon:
            raise ValueError("healing marker exceeds observation horizon")
        keys = set()
        for a in self.actions:
            if a.at > self.horizon or a.op in ("commit", "cancel", "prepare"):
                raise ValueError("expected reservation-only demand within the horizon")
            if a.op == "reserve":
                if (
                    not a.key
                    or a.key.startswith("policy_")
                    or a.amount < 1
                    or a.amount > 2**63 - 1
                    or a.key in keys
                ):
                    raise ValueError(
                        "use positive amounts and unique keys outside the policy_ namespace"
                    )
                keys.add(a.key)
            if a.op == "link" and a.link:
                p = a.link
                if p.jitter or p.reorder or p.loss not in (0, 1) or p.duplicate not in (0, 1):
                    raise ValueError("use deterministic link schedules for paired experiments")
        if any(k not in keys or not options for k, options in self.choices.items()):
            raise ValueError("invalid request choices")
        self.scenario(self.seeds[0], "B5", self.actions)
        return self

    def freeze(self, seed: int) -> tuple[Action, ...]:
        rng = random.Random(seed)
        return tuple(
            a.model_copy(update={"amount": rng.choice(self.choices[a.key])})
            if a.op == "reserve" and a.key in self.choices
            else a
            for a in sorted(self.actions, key=lambda x: x.at)
        )

    def scenario(self, seed: int, policy: str, actions: tuple[Action, ...]) -> Scenario:
        adaptive = policy in ("B4", "B5")
        settings = Settings(
            policy="greedy" if policy == "B4" else "pard",
            alpha_percent=self.alpha_percent,
            max_age=self.max_age,
        )
        return Scenario(
            seed=seed,
            grants=equal(self.capacity, self.weights),
            allocation="weighted" if policy == "B3" else "equal",
            weights=self.weights if policy == "B3" else {},
            priorities=self.priorities,
            buffers=self.buffers,
            adaptive=settings if adaptive else None,
            actions=tuple(
                a for a in actions if adaptive or a.op not in ("advertise", "rebalance")
            ),
        )


def digest(value: object) -> str:
    return hashlib.sha256(encode(value).encode()).hexdigest()
