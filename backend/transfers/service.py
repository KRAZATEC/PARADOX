"""Local escrow transfer transactions. Peer I/O happens after these methods return."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Literal

from pydantic import TypeAdapter
from sqlalchemy import Connection, text

from backend.domain import Amount, Balance, Identifier, Preparation, Value
from backend.journal.audit import Conflict, quarantine
from backend.journal.local import append_event, encode, next_event
from backend.journal.service import reconstruct
from backend.journal.validation import Event
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Rejection
from backend.transfers.proof import InvalidProof, Proof, build, require, retain, validate


class Prepare(Value):
    resource_id: Identifier
    destination: Identifier
    amount: Amount
    idempotency_key: Identifier


class Status(Preparation):
    state: Literal["pending_ack", "acknowledged"]


decode = TypeAdapter(Preparation | Rejection).validate_json


class Transfers:
    def __init__(self, store: SQLiteStore):
        self.store = store
        self.identity = store.identity
        self.local = self.identity.grant.node_id

    def prepare(
        self, resource_id: str, destination: str, amount: int, idempotency_key: str
    ) -> Preparation | Rejection:
        with self.store.writer() as (conn, balance):
            cmd = Prepare(
                resource_id=resource_id,
                destination=destination,
                amount=amount,
                idempotency_key=idempotency_key,
            )
            request = encode(
                dict(operation="prepare", **cmd.model_dump(exclude={"idempotency_key"}))
            )
            prior = conn.execute(
                text("SELECT request,result FROM command_results WHERE request_key=:key"),
                dict(key=idempotency_key),
            ).first()
            if prior:
                if prior[0] != request:
                    return Rejection(error="key_conflict")
                return decode(prior[1])
            result: Preparation | Rejection
            if resource_id != self.identity.genesis.resource_id:
                result = Rejection(error="unknown_resource")
            elif destination == self.local or destination not in {
                n.node_id for n in self.identity.genesis.nodes
            }:
                result = Rejection(error="invalid_destination")
            elif amount > balance.available:
                result = Rejection(error="insufficient_rights")
            else:
                result = self._export(conn, cmd)
            conn.execute(
                text(
                    "INSERT INTO command_results(request_key,request,result) "
                    "VALUES(:key,:req,:result)"
                ),
                dict(key=idempotency_key, req=request, result=result.model_dump_json()),
            )
            return result

    def _export(self, conn: Connection, cmd: Prepare) -> Preparation:
        event = next_event(conn, self.identity)
        transfer = Preparation(
            transfer_id=event.event_id,
            sender=self.local,
            destination=cmd.destination,
            amount=cmd.amount,
        )
        debit = conn.execute(
            text(
                "UPDATE balance SET available=available-:x WHERE singleton=1 AND available>=:x"
            ),
            dict(x=cmd.amount),
        )
        require(debit.rowcount == 1)
        payload = transfer.model_dump(exclude={"sender"})
        append_event(conn, self.identity, event, "prepare", payload)
        conn.execute(
            text(
                "INSERT INTO exports(transfer_id,destination,amount) "
                "VALUES(:transfer_id,:destination,:amount)"
            ),
            payload,
        )
        return transfer

    def status(self, tid: str) -> Status | None:
        with self.store.engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT destination,amount,receipt_id FROM exports "
                    "LEFT JOIN acknowledgements USING(transfer_id) WHERE transfer_id=:id"
                ),
                dict(id=tid),
            ).first()
            if not row:
                return None
            return Status(
                sender=self.local,
                destination=row[0],
                amount=row[1],
                transfer_id=tid,
                state="acknowledged" if row[2] else "pending_ack",
            )

    def pending(self) -> list[str]:
        with self.store.engine.connect() as conn:
            return list(
                conn.scalars(
                    text(
                        "SELECT transfer_id FROM exports "
                        "LEFT JOIN acknowledgements USING(transfer_id) "
                        "WHERE receipt_id IS NULL ORDER BY transfer_id"
                    )
                )
            )

    def certificate(self, tid: str) -> Proof:
        with self.store.engine.connect() as conn:
            require(
                conn.scalar(text("SELECT 1 FROM exports WHERE transfer_id=:id"), dict(id=tid))
                == 1
            )
            return build(conn, tid)

    @contextmanager
    def _import_proof(self, events: list[Event]) -> Iterator[tuple[Connection, Balance]]:
        conflict = None
        with self.store.writer() as (conn, balance):
            try:
                with conn.begin_nested():
                    retain(conn, self.local, events)
            except Conflict as exc:
                # Roll back partial evidence before committing only the audit record.
                quarantine(conn, exc.eid, exc.raw, "identity_conflict")
                conflict = exc
            else:
                yield conn, balance
                if conn.scalar(text("SELECT 1 FROM buffered_events LIMIT 1")):
                    reconstruct(conn, self.identity, write=True)
        if conflict is not None:
            raise conflict

    def accept(self, certificate: Proof) -> Proof:
        events = validate(certificate, self.identity, "prepare")
        prep = events[-1]
        require(prep.payload["destination"] == self.local)
        tid = prep.event_id
        with self._import_proof(events) as (conn, balance):
            rid = conn.scalar(
                text("SELECT receipt_id FROM imports WHERE transfer_id=:id"), dict(id=tid)
            )
            if not rid:
                amount = int(prep.payload["amount"])
                require(balance.total + amount <= self.identity.genesis.capacity)
                conn.execute(
                    text("UPDATE balance SET available=available+:x WHERE singleton=1"),
                    dict(x=amount),
                )
                event = next_event(conn, self.identity)
                rid = event.event_id
                payload = dict(
                    prep.payload, sender=prep.origin_node_id, preparation_hash=prep.event_hash
                )
                append_event(conn, self.identity, event, "accept", payload, tid)
                conn.execute(
                    text("INSERT INTO imports(transfer_id,receipt_id) VALUES(:id,:rid)"),
                    dict(id=tid, rid=rid),
                )
        with self.store.engine.connect() as conn:
            return build(conn, rid)

    def acknowledge(self, tid: str, receipt: Proof) -> None:
        events = validate(receipt, self.identity, "accept")
        ack = events[-1]
        require(ack.payload["sender"] == self.local and ack.payload["transfer_id"] == tid)
        with self._import_proof(events) as (conn, _):
            row = conn.execute(
                text(
                    "SELECT destination,amount,receipt_id FROM exports "
                    "LEFT JOIN acknowledgements "
                    "USING(transfer_id) WHERE transfer_id=:id"
                ),
                dict(id=tid),
            ).first()
            if not row:
                raise InvalidProof("unknown export")
            require(row[0] == ack.origin_node_id and row[1] == ack.payload["amount"])
            if row[2]:
                require(row[2] == ack.event_id)
                return
            event = next_event(conn, self.identity)
            append_event(
                conn,
                self.identity,
                event,
                "acknowledge",
                dict(ack.payload, receipt_id=ack.event_id),
                ack.event_id,
            )
            conn.execute(
                text(
                    "INSERT INTO acknowledgements(transfer_id,receipt_id,event_id) "
                    "VALUES(:id,:rid,:eid)"
                ),
                dict(id=tid, rid=ack.event_id, eid=event.event_id),
            )
