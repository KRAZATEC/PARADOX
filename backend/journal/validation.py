"""Canonical event validation shared by replay and signed transfers."""

import hashlib
from typing import Annotated, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field, ValidationError

from backend.domain import Amount, Identifier, Value
from backend.journal.local import encode, event_id_for
from backend.runtime.identity import Identity

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class InvalidProof(ValueError):
    """The submitted ancestry cannot authorize this operation."""


class Event(Value):
    schema_version: Amount
    event_id: Digest
    cluster_id: Identifier
    origin_node_id: Identifier
    origin_epoch: Amount
    origin_sequence: Amount
    resource_id: Identifier
    event_type: Literal["reserve", "commit", "cancel", "prepare", "accept", "acknowledge"]
    payload: dict[str, str | Amount]
    dependencies: list[Digest]
    previous_hash: Digest
    event_hash: Digest
    signature: Annotated[str, Field(pattern=r"^[0-9a-f]{128}$")]


def require(condition: bool) -> None:
    if not condition:
        raise InvalidProof("invalid signed transfer or missing dependency")


def cause_of(e: Event, seen: dict[str, Event], members: set[str]) -> str:
    p = e.payload
    amount = p.get("amount")
    require(isinstance(amount, int))
    if e.event_type in ("reserve", "commit", "cancel"):
        rid = str(p.get("reservation_id"))
        require(set(p) == {"amount", "reservation_id"})
        if e.event_type == "reserve":
            require(rid == e.event_id)
            return ""
        opening = seen[rid]
        require(
            opening.event_type == "reserve"
            and opening.origin_node_id == e.origin_node_id
            and p == opening.payload
        )
        return rid
    tid = str(p["transfer_id"])
    if e.event_type == "prepare":
        require(
            set(p) == {"amount", "transfer_id", "destination"}
            and tid == e.event_id
            and p["destination"] in members
            and p["destination"] != e.origin_node_id
        )
        return ""
    prep = seen[tid]
    require(prep.event_type == "prepare")
    expected = dict(prep.payload, sender=prep.origin_node_id, preparation_hash=prep.event_hash)
    if e.event_type == "accept":
        require(e.origin_node_id == expected["destination"] and p == expected)
        return tid
    rid = str(p["receipt_id"])
    receipt = seen[rid]
    require(
        receipt.event_type == "accept"
        and receipt.payload == expected
        and e.origin_node_id == prep.origin_node_id
        and p == dict(expected, receipt_id=rid)
    )
    return rid


class Verifier:
    def __init__(self, identity: Identity):
        self.genesis = identity.genesis
        self.manifest = identity.digest
        self.keys = {
            n.node_id: Ed25519PublicKey.from_public_bytes(bytes.fromhex(n.public_key))
            for n in self.genesis.nodes
        }

    def parse(self, raw: str) -> Event:
        try:
            e = Event.model_validate_json(raw)
            origin = e.origin_node_id
            seq = e.origin_sequence
            require(
                encode(e.model_dump()) == raw
                and e.schema_version == e.origin_epoch == 1
                and e.cluster_id == self.genesis.cluster_id
                and e.resource_id == self.genesis.resource_id
                and e.event_id == event_id_for(self.manifest, origin, seq)
            )
            unsigned = e.model_dump(exclude={"event_hash", "signature"})
            digest = hashlib.sha256(encode(unsigned).encode()).digest()
            require(digest.hex() == e.event_hash)
            self.keys[origin].verify(bytes.fromhex(e.signature), b"PARADOX/v1/event/" + digest)
            deps = set()
            if seq > 1:
                deps.add(event_id_for(self.manifest, origin, seq - 1))
            else:
                require(e.previous_hash == "0" * 64)
            field = {
                "commit": "reservation_id",
                "cancel": "reservation_id",
                "accept": "transfer_id",
                "acknowledge": "receipt_id",
            }.get(e.event_type)
            if field:
                deps.add(str(e.payload[field]))
            require(e.dependencies == sorted(deps) and e.event_id not in deps)
            require(isinstance(e.payload.get("amount"), int))
            return e
        except (KeyError, ValidationError, InvalidSignature) as exc:
            raise InvalidProof("invalid event encoding, signature or identity") from exc

    def check_links(self, e: Event, seen: dict[str, Event]) -> None:
        try:
            cause_of(e, seen, set(self.keys))
            if e.origin_sequence > 1:
                prev = event_id_for(self.manifest, e.origin_node_id, e.origin_sequence - 1)
                require(seen[prev].event_hash == e.previous_hash)
        except KeyError as exc:
            raise InvalidProof("missing causal predecessor") from exc
