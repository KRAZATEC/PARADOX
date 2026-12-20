"""Simulator demand telemetry. No reads from the global invariant observer."""

import hashlib
from dataclasses import dataclass, field
from fractions import Fraction

from backend.domain import Reservation
from backend.journal.local import encode
from backend.journal.service import Journal
from backend.policies.allocation import Proposal, Route, Sample, plan
from backend.reservations.service import Rejection
from simulator.network import Action, Advertisement, Message, Network, Scenario


@dataclass
class Demand:
    counted: set[str] = field(default_factory=set)
    requested: int = 0
    served: int = 0
    history: list[int] = field(default_factory=list)
    window_units: int = 0
    denied: int = 0
    last_denied: int = 0
    reports: dict[str, Advertisement] = field(default_factory=dict)

    def observe(self, key: str, amount: int, result: Reservation | Rejection) -> None:
        if key in self.counted or (
            isinstance(result, Rejection) and result.error != "insufficient_rights"
        ):
            return
        self.counted.add(key)
        self.requested += amount
        self.window_units += amount
        if isinstance(result, Reservation):
            self.served += amount
        else:
            self.denied += amount

    def sample(self, scenario: Scenario, name: str, available: int) -> Sample:
        return Sample(
            node=name,
            available=available,
            outstanding=self.denied if self.window_units else self.last_denied,
            history=tuple(self.history),
            priority=scenario.priorities.get(name, 1),
            buffer=scenario.buffers.get(name, 0),
        )

    def advertise(self, scenario: Scenario, net: Network, journal: Journal) -> None:
        name = journal.store.identity.grant.node_id
        self.history.append(self.window_units)
        self.last_denied = self.denied
        self.window_units = self.denied = 0
        projection = journal.replay().projection
        imports = tuple(
            sorted(
                t.transfer_id
                for t in projection.prepared
                if t.destination == name and t.transfer_id in projection.accepted
            )
        )
        report = Advertisement(
            at=net.clock.now,
            window=len(self.history),
            sample=self.sample(scenario, name, journal.store.balance().available),
            imports=imports,
        )
        for peer in sorted(scenario.grants):
            if peer != name:
                net.send(Message(name, peer, "demand", report))

    def receive(self, report: Advertisement) -> None:
        name = report.sample.node
        prior = self.reports.get(name)
        if prior is None or report.window > prior.window:
            self.reports[name] = report

    def decide(
        self, scenario: Scenario, net: Network, journal: Journal
    ) -> tuple[Proposal, ...]:
        settings = scenario.adaptive
        assert settings is not None
        name = journal.store.identity.grant.node_id
        samples = [self.sample(scenario, name, journal.store.balance().available)]
        routes = []
        projection = journal.replay().projection
        for peer, report in sorted(self.reports.items()):
            if net.clock.now - report.at > settings.max_age:
                continue
            # Count this donor's exports missing from the recipient's last snapshot.
            # A receipt may have been lost even though the report includes the credit.
            incoming = sum(
                t.amount
                for t in projection.prepared
                if t.sender == name
                and t.destination == peer
                and t.transfer_id not in report.imports
            )
            samples.append(report.sample.model_copy(update={"incoming": incoming}))
            link = net.links[name, peer]
            reliability = int((1 - Fraction(str(link.loss))) * 1_000_000)
            routes.append(
                Route(
                    source=name,
                    destination=peer,
                    reachable=link.enabled and "certificate" not in link.drop,
                    reliability_ppm=reliability,
                    cost=link.latency if link.cost is None else link.cost,
                )
            )
        return plan(settings, samples, routes)


def command(decision: Action, proposal: Proposal) -> Action:
    key = hashlib.sha256(encode([decision.key, proposal.source, proposal.destination]).encode())
    return Action(
        at=decision.at,
        op="prepare",
        node=proposal.source,
        peer=proposal.destination,
        amount=proposal.amount,
        key="policy_" + key.hexdigest(),
    )
