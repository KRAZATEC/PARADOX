"""Durable dependency buffering and read-only replay of a node's known history."""

from collections.abc import Iterable

from sqlalchemy import Connection, text

from backend.domain import Balance, Value, Verdict
from backend.journal.audit import quarantine
from backend.journal.local import encode
from backend.journal.replay import Projection, Replay
from backend.journal.validation import Event, InvalidProof, Verifier
from backend.persistence.sqlite import SQLiteStore
from backend.runtime.identity import Identity


class CorruptHistory(ValueError):
    """An already accepted record cannot be reconstructed safely."""


class Report(Value):
    projection: Projection
    waiting: dict[str, list[str]]
    quarantined: int
    local_mismatches: tuple[str, ...]
    global_status: Verdict = Verdict.UNKNOWN


class AuditEntry(Value):
    fingerprint: str
    event_id: str | None
    reason: str
    body: str


def load(conn: Connection, identity: Identity) -> tuple[Verifier, dict[str, Event]]:
    verifier = Verifier(identity)
    events: dict[str, Event] = {}
    records = conn.execute(
        text(
            "SELECT event_id,:node,origin_sequence,event_hash,body FROM local_events "
            "UNION ALL SELECT event_id,origin,sequence,NULL,body FROM evidence"
        ),
        dict(node=identity.grant.node_id),
    )
    for eid, origin, seq, digest, raw in records:
        try:
            e = verifier.parse(raw)
        except InvalidProof as exc:
            raise CorruptHistory("invalid stored signature or encoding") from exc
        if (
            e.event_id != eid
            or e.origin_node_id != origin
            or e.origin_sequence != seq
            or eid in events
            or (digest is not None and digest != e.event_hash)
            or (digest is None and origin == identity.grant.node_id)
        ):
            raise CorruptHistory("journal index mismatch")
        events[eid] = e
    return verifier, events


def reconstruct(
    conn: Connection, identity: Identity, raw_events: Iterable[str] = (), *, write: bool = False
) -> Replay:
    verifier, events = load(conn, identity)
    accepted = set(events)
    buffered = set()
    for eid, origin, seq, raw in conn.execute(
        text("SELECT event_id,origin,sequence,body FROM buffered_events")
    ):
        try:
            e = verifier.parse(raw)
        except InvalidProof as exc:
            raise CorruptHistory("invalid buffered signature or encoding") from exc
        if (
            eid != e.event_id
            or origin != e.origin_node_id
            or seq != e.origin_sequence
            or origin == identity.grant.node_id
            or (eid in events and events[eid] != e)
        ):
            raise CorruptHistory("buffer index mismatch")
        events[eid] = e
        buffered.add(eid)
    for raw in raw_events:
        try:
            e = verifier.parse(raw)
        except InvalidProof:
            quarantine(conn, None, raw, "invalid_envelope")
            continue
        eid = e.event_id
        if eid in events:
            if e != events[eid]:
                quarantine(conn, eid, raw, "identity_conflict")
        elif e.origin_node_id == identity.grant.node_id:
            quarantine(conn, eid, raw, "unknown_local_origin")
        else:
            events[eid] = e
    replay = Replay(verifier)
    replay.run(events)
    if not accepted.issubset(replay.seen):
        raise CorruptHistory("stored journal has missing causes or invalid effects")
    if write:
        for eid in buffered - replay.waiting.keys():
            conn.execute(text("DELETE FROM buffered_events WHERE event_id=:id"), dict(id=eid))
        for eid, reason in replay.invalid.items():
            quarantine(conn, eid, encode(events[eid].model_dump()), reason)
        for eid in events.keys() - accepted - replay.invalid.keys():
            if eid in buffered and eid in replay.waiting:
                continue
            e = events[eid]
            table = "buffered_events" if eid in replay.waiting else "evidence"
            conn.execute(
                text(
                    f"INSERT INTO {table}(event_id,origin,sequence,body) VALUES(:id,:n,:s,:raw)"
                ),
                dict(
                    id=eid, n=e.origin_node_id, s=e.origin_sequence, raw=encode(e.model_dump())
                ),
            )
    return replay


def compare(conn: Connection, balance: Balance, r: Replay) -> tuple[str, ...]:
    local = balance.node_id
    errors = [] if r.balances[local] == balance else ["balance"]
    records = {
        "reservations": (
            "reservation_id,amount,state",
            {
                (v.reservation_id, v.amount, v.state.value)
                for v in r.reservations.values()
                if v.node_id == local
            },
        ),
        "exports": (
            "transfer_id,destination,amount",
            {
                (t.transfer_id, t.destination, t.amount)
                for t in r.prepared.values()
                if t.sender == local
            },
        ),
        "imports": (
            "transfer_id,receipt_id",
            {
                (tid, rid)
                for tid, rid in r.accepted.items()
                if r.prepared[tid].destination == local
            },
        ),
        "acknowledgements": (
            "transfer_id,receipt_id,event_id",
            {
                (tid, r.accepted[tid], eid)
                for tid, eid in r.acknowledged.items()
                if r.prepared[tid].sender == local
            },
        ),
    }
    for table, (columns, expected) in records.items():
        actual = {tuple(row) for row in conn.execute(text(f"SELECT {columns} FROM {table}"))}
        if actual != expected:
            errors.append(table)
    return tuple(errors)


def report(conn: Connection, balance: Balance, replay: Replay) -> Report:
    return Report(
        projection=replay.projection(),
        waiting=replay.waiting,
        quarantined=conn.execute(text("SELECT COUNT(*) FROM quarantine")).scalar_one(),
        local_mismatches=compare(conn, balance, replay),
    )


class Journal:
    def __init__(self, store: SQLiteStore):
        self.store = store

    def ingest(self, events: Iterable[str]) -> Report:
        with self.store.writer() as (conn, balance):
            replay = reconstruct(conn, self.store.identity, events, write=True)
            return report(conn, balance, replay)

    def replay(self) -> Report:
        with self.store.snapshot() as (conn, balance):
            return report(conn, balance, reconstruct(conn, self.store.identity))

    def audit(self) -> list[AuditEntry]:
        with self.store.snapshot() as (conn, _):
            return [
                AuditEntry.model_validate(dict(row))
                for row in conn.execute(
                    text("SELECT * FROM quarantine ORDER BY fingerprint")
                ).mappings()
            ]

    def events(self) -> list[str]:
        with self.store.snapshot() as (conn, _):
            replay = reconstruct(conn, self.store.identity)
            return [encode(e.model_dump()) for e in replay.seen.values()]
