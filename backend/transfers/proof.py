"""Self-contained signed ancestry for local preparation and acceptance events."""

from typing import Annotated

from pydantic import Field
from sqlalchemy import Connection, text

from backend.domain import Value
from backend.journal.audit import Conflict
from backend.journal.local import encode
from backend.journal.replay import Replay
from backend.journal.validation import (
    Event,
    Verifier,
)
from backend.journal.validation import InvalidProof as InvalidProof
from backend.journal.validation import require as require
from backend.runtime.identity import Identity


class Proof(Value):
    events: Annotated[list[str], Field(min_length=1)]


def build(conn: Connection, root: str) -> Proof:
    """Iterative postorder keeps deep origin chains off the Python stack."""
    stack = [(root, False)]
    bodies: dict[str, str] = {}
    ordered: list[str] = []
    while stack:
        eid, expanded = stack.pop()
        if expanded:
            ordered.append(bodies[eid])
        elif eid not in bodies:
            raw = conn.execute(
                text(
                    "SELECT body FROM local_events WHERE event_id=:id UNION ALL "
                    "SELECT body FROM evidence WHERE event_id=:id"
                ),
                dict(id=eid),
            ).scalar_one()
            bodies[eid] = raw
            stack.append((eid, True))
            stack.extend((dep, False) for dep in Event.model_validate_json(raw).dependencies)
    return Proof(events=ordered)


def validate(proof: Proof, identity: Identity, kind: str) -> list[Event]:
    verifier = Verifier(identity)
    replay = Replay(verifier)
    roots: set[str] = set()
    for raw in proof.events:
        e = verifier.parse(raw)
        require(e.event_id not in replay.seen)
        replay.apply(e)
        roots.difference_update(e.dependencies)
        roots.add(e.event_id)
    events = list(replay.seen.values())
    require(len(roots) == 1 and events[-1].event_type == kind)
    return events


def retain(conn: Connection, local: str, events: list[Event]) -> None:
    """Called inside the effect transaction. Never import a local-origin claim."""
    for e in events:
        raw = encode(e.model_dump())
        if e.origin_node_id == local:
            existing = conn.scalar(
                text("SELECT body FROM local_events WHERE event_id=:id"), dict(id=e.event_id)
            )
            if existing != raw:
                raise Conflict(e.event_id, raw)
        else:
            pending = conn.scalar(
                text("SELECT body FROM buffered_events WHERE event_id=:id"), dict(id=e.event_id)
            )
            if pending is not None and pending != raw:
                raise Conflict(e.event_id, raw)
            existing = conn.scalar(
                text("SELECT body FROM evidence WHERE event_id=:id"), dict(id=e.event_id)
            )
            if existing is not None:
                if existing != raw:
                    raise Conflict(e.event_id, raw)
            else:
                conn.execute(
                    text(
                        "INSERT INTO evidence(event_id,origin,sequence,body) "
                        "VALUES(:id,:origin,:seq,:body)"
                    ),
                    dict(
                        id=e.event_id, origin=e.origin_node_id, seq=e.origin_sequence, body=raw
                    ),
                )
