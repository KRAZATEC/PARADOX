"""Signed pull requests and bounded causal-prefix exchange."""

import asyncio
import json
import logging
from typing import Literal, Protocol

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy.exc import SQLAlchemyError

from backend.domain import Identifier, Quantity, Value
from backend.journal.local import encode
from backend.journal.service import Journal
from backend.journal.validation import Event

PAGE = 64
PREFIX = b"PARADOX/v1/sync/"
log = logging.getLogger("paradox.replication")


class Packet(Value):
    sender: Identifier
    destination: Identifier
    manifest: str
    kind: Literal["probe", "summary", "fetch", "batch"]
    sequences: dict[Identifier, Quantity]
    events: list[str]
    signature: str


class InvalidPacket(ValueError):
    """Message is outside the configured cluster, route or range."""


class Exchange(Protocol):
    async def exchange(self, packet: Packet) -> Packet: ...


class Replica:
    def __init__(self, journal: Journal):
        self.journal = journal
        self.identity = journal.store.identity
        self.node = self.identity.grant.node_id
        self.keys = {
            n.node_id: Ed25519PublicKey.from_public_bytes(bytes.fromhex(n.public_key))
            for n in self.identity.genesis.nodes
        }

    def _packet(
        self,
        peer: str,
        kind: Literal["probe", "summary", "fetch", "batch"],
        sequences: dict[str, int],
        events: list[str] | None = None,
    ) -> Packet:
        if peer not in self.keys or peer == self.node:
            raise InvalidPacket("invalid destination")
        body = dict(
            sender=self.node,
            destination=peer,
            manifest=self.identity.digest,
            kind=kind,
            sequences=sequences,
            events=events or [],
        )
        sig = self.identity.signing_key.sign(PREFIX + encode(body).encode())
        return Packet.model_validate(dict(body, signature=sig.hex()))

    def _check(self, p: Packet) -> None:
        if (
            p.destination != self.node
            or p.sender == self.node
            or p.manifest != self.identity.digest
            or p.sender not in self.keys
            or not p.sequences.keys() <= self.keys.keys()
            or len(p.events) > PAGE
            or (p.kind != "batch" and p.events)
        ):
            raise InvalidPacket("wrong route, scope or payload")
        try:
            body = p.model_dump(exclude={"signature"})
            self.keys[p.sender].verify(
                bytes.fromhex(p.signature), PREFIX + encode(body).encode()
            )
        except (InvalidSignature, ValueError) as exc:
            raise InvalidPacket("invalid peer signature") from exc

    def probe(self, peer: str) -> Packet:
        return self._packet(peer, "probe", {})

    def requests(self, summary: Packet) -> list[Packet]:
        self._check(summary)
        if summary.kind != "summary" or summary.sequences.keys() != self.keys.keys():
            raise InvalidPacket("incomplete summary")
        local = self.journal.replay().projection.sequences
        return [
            self._packet(summary.sender, "fetch", {origin: local[origin] + 1})
            for origin, high in sorted(summary.sequences.items())
            if origin != self.node and high > local[origin]
        ]

    def respond(self, request: Packet) -> Packet:
        self._check(request)
        if request.kind == "probe" and not request.sequences:
            return self._packet(
                request.sender, "summary", self.journal.replay().projection.sequences
            )
        if request.kind != "fetch" or len(request.sequences) != 1:
            raise InvalidPacket("invalid request")
        origin, start = next(iter(request.sequences.items()))
        if start == 0:
            raise InvalidPacket("sequence starts at one")
        page = []
        for raw in self.journal.events():
            e = Event.model_validate_json(raw)
            if e.origin_node_id == origin and start <= e.origin_sequence < start + PAGE:
                page.append(raw)
        return self._packet(request.sender, "batch", request.sequences, page)

    def receive(self, batch: Packet) -> None:
        self._check(batch)
        if batch.kind != "batch" or len(batch.sequences) != 1:
            raise InvalidPacket("invalid event batch")
        origin, start = next(iter(batch.sequences.items()))
        if start == 0 or origin == self.node:
            raise InvalidPacket("invalid origin range")
        for offset, raw in enumerate(batch.events):
            e = Event.model_validate_json(raw)
            if e.origin_node_id != origin or e.origin_sequence != start + offset:
                raise InvalidPacket("non-contiguous range")
        if batch.events:
            self.journal.ingest(batch.events)

    async def pull(self, peer: str, transport: Exchange) -> None:
        summary = await transport.exchange(self.probe(peer))
        if summary.sender != peer:
            raise InvalidPacket("unexpected responder")
        for request in await asyncio.to_thread(self.requests, summary):
            batch = await transport.exchange(request)
            if batch.sender != peer or batch.sequences != request.sequences:
                raise InvalidPacket("unexpected reply")
            await asyncio.to_thread(self.receive, batch)

    async def run(self, peers: tuple[str, ...], transport: Exchange) -> None:
        while True:
            for peer in peers:
                try:
                    await self.pull(peer, transport)
                except (OSError, ValueError, httpx.HTTPError, SQLAlchemyError) as exc:
                    log.warning(
                        json.dumps(
                            dict(event="sync_deferred", peer=peer, error=type(exc).__name__)
                        )
                    )
            await asyncio.sleep(2)
