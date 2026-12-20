"""Pure integer apportionment and adaptive escrow recommendations."""

from collections.abc import Iterable, Mapping
from fractions import Fraction
from math import ceil
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from backend.domain import Amount, Identifier, Quantity, Value

_units = TypeAdapter(Quantity)
_names = TypeAdapter(list[Identifier])
Count = Annotated[int, Field(ge=0)]
_counts = TypeAdapter(dict[Identifier, Count])


def equal(capacity: int, nodes: Iterable[str]) -> dict[str, int]:
    """Assign indivisible leftovers in ascending node ID order."""
    total = _units.validate_python(capacity, strict=True)
    members = sorted(_names.validate_python(list(nodes), strict=True))
    if not members or len(set(members)) != len(members):
        raise ValueError("expected a nonempty collection of distinct nodes")
    base, extra = divmod(total, len(members))
    return {n: base + int(i < extra) for i, n in enumerate(members)}


def weighted(capacity: int, demand: Mapping[str, int]) -> dict[str, int]:
    """Hamilton's largest remainder method, using integer products throughout."""
    total = _units.validate_python(capacity, strict=True)
    weights = _counts.validate_python(dict(demand), strict=True)
    denominator = sum(weights.values())
    if not denominator:
        return equal(total, weights)
    quotas = {n: divmod(total * weights[n], denominator) for n in sorted(weights)}
    grants = {n: q for n, (q, _) in quotas.items()}
    ranking = sorted(quotas, key=lambda n: (-quotas[n][1], n))
    for n in ranking[: total - sum(grants.values())]:
        grants[n] += 1
    return grants


def fairness(requested: Mapping[str, int], fulfilled: Mapping[str, int]) -> float | None:
    """Jain index over fulfillment ratios. No demand is undefined, no service is zero."""
    demand = _counts.validate_python(dict(requested), strict=True)
    served = _counts.validate_python(dict(fulfilled), strict=True)
    if demand.keys() != served.keys() or any(served[n] > d for n, d in demand.items()):
        raise ValueError("expected matching node sets and fulfillment within demand")
    ratios = [Fraction(served[n], d) for n, d in demand.items() if d]
    if not ratios:
        return None
    squares = sum(x * x for x in ratios)
    return float(sum(ratios) ** 2 / (len(ratios) * squares)) if squares else 0.0


class Settings(Value):
    policy: Literal["greedy", "pard"]
    alpha_percent: Annotated[int, Field(ge=1, le=100)] = 50
    max_age: Quantity = 20


class Sample(Value):
    node: Identifier
    available: Quantity
    outstanding: Count = 0
    history: tuple[Count, ...] = ()
    priority: Amount = 1
    buffer: Quantity = 0
    incoming: Count = 0


class Route(Value):
    source: Identifier
    destination: Identifier
    reachable: bool = True
    reliability_ppm: Annotated[int, Field(ge=0, le=1_000_000)] = 1_000_000
    cost: Quantity = 0


class Proposal(Value):
    source: Identifier
    destination: Identifier
    amount: Amount


def forecast(sample: Sample, settings: Settings) -> Fraction:
    """Initialize with the oldest sample, including zero-demand windows."""
    if not sample.history:
        return Fraction(0)
    alpha = Fraction(settings.alpha_percent, 100)
    value = Fraction(sample.history[0])
    for units in sample.history[1:]:
        value = alpha * units + (1 - alpha) * value
    return value


def plan(
    settings: Settings, samples: Iterable[Sample], routes: Iterable[Route]
) -> tuple[Proposal, ...]:
    """Allocate only snapshot surplus. An expected import never finances an export."""
    supply: dict[str, int] = {}
    need: dict[str, int] = {}
    priority: dict[str, int] = {}
    for sample in samples:
        node = sample.node
        if node in supply:
            raise ValueError("duplicate sample")
        floor = sample.outstanding
        if settings.policy == "pard":
            floor = max(floor, ceil(forecast(sample, settings)))
        supply[node] = max(0, sample.available - floor - sample.buffer)
        need[node] = max(0, floor - sample.available - sample.incoming)
        priority[node] = sample.priority

    edges: dict[tuple[str, str], Fraction] = {}
    seen = set()
    for route in routes:
        src, dst = route.source, route.destination
        if src == dst or src not in supply or dst not in supply or (src, dst) in seen:
            raise ValueError("invalid or repeated directed route")
        seen.add((src, dst))
        if route.reachable and route.reliability_ppm:
            edges[src, dst] = (
                Fraction(priority[dst] * route.reliability_ppm, 1_000_000 * (1 + route.cost))
                if settings.policy == "pard"
                else Fraction(1)
            )

    proposals: list[Proposal] = []
    while True:
        candidates = [
            (-factor * need[dst], -supply[src], src, dst)
            for (src, dst), factor in edges.items()
            if supply[src] and need[dst]
        ]
        if not candidates:
            return tuple(proposals)
        _, _, src, dst = min(candidates)
        amount = min(supply[src], need[dst])
        supply[src] -= amount
        need[dst] -= amount
        proposals.append(Proposal(source=src, destination=dst, amount=amount))
