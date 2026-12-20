"""Append one canonical, signed event to the current SQLite transaction."""

import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import Connection, text

from backend.runtime.identity import Identity


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@dataclass(frozen=True)
class NextEvent:
    sequence: int
    event_id: str
    previous_id: str
    previous_hash: str


def event_id_for(manifest: str, origin: str, sequence: int) -> str:
    return hashlib.sha256(encode([manifest, origin, 1, sequence]).encode()).hexdigest()


def next_event(conn: Connection, identity: Identity) -> NextEvent:
    head = conn.execute(
        text(
            "SELECT origin_sequence,event_id,event_hash FROM local_events "
            "ORDER BY origin_sequence DESC LIMIT 1"
        )
    ).first()
    sequence = head[0] + 1 if head else 1
    event_id = event_id_for(identity.digest, identity.grant.node_id, sequence)
    return NextEvent(sequence, event_id, head[1] if head else "", head[2] if head else "0" * 64)


def append(
    conn: Connection,
    identity: Identity,
    event: NextEvent,
    operation: str,
    reservation_id: str,
    amount: int,
) -> None:
    append_event(
        conn,
        identity,
        event,
        operation,
        dict(reservation_id=reservation_id, amount=amount),
        reservation_id,
    )


def append_event(
    conn: Connection,
    identity: Identity,
    event: NextEvent,
    operation: str,
    payload: dict[str, str | int],
    cause: str = "",
) -> None:
    dependencies = {event.previous_id, cause} - {"", event.event_id}
    body: dict[str, object] = dict(
        schema_version=1,
        event_id=event.event_id,
        cluster_id=identity.genesis.cluster_id,
        origin_node_id=identity.grant.node_id,
        origin_epoch=1,
        origin_sequence=event.sequence,
        resource_id=identity.genesis.resource_id,
        event_type=operation,
        payload=payload,
        dependencies=sorted(dependencies),
        previous_hash=event.previous_hash,
    )
    digest = hashlib.sha256(encode(body).encode()).digest()
    body["event_hash"] = digest.hex()
    body["signature"] = identity.signing_key.sign(b"PARADOX/v1/event/" + digest).hex()
    conn.execute(
        text(
            "INSERT INTO local_events(origin_sequence,event_id,event_hash,body) "
            "VALUES(:seq,:id,:hash,:body)"
        ),
        dict(seq=event.sequence, id=event.event_id, hash=digest.hex(), body=encode(body)),
    )
