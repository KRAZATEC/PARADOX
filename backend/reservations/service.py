"""Local reservation commands. Return only after the writer context commits."""

from typing import Literal

from pydantic import TypeAdapter
from sqlalchemy import Connection, text

from backend.domain import Amount, Identifier, Lifecycle, Reservation, Value
from backend.journal.local import append, encode, next_event
from backend.ledger.escrow import move
from backend.persistence.sqlite import SQLiteStore


class Key(Value):
    idempotency_key: Identifier


class Reserve(Key):
    resource_id: Identifier
    amount: Amount


class Finish(Key):
    reservation_id: Identifier


class Rejection(Value):
    error: Literal[
        "unknown_resource",
        "insufficient_rights",
        "unknown_reservation",
        "already_final",
        "key_conflict",
        "invalid_destination",
    ]


Result = Reservation | Rejection
Operation = Literal["reserve", "commit", "cancel"]


class Reservations:
    def __init__(self, store: SQLiteStore):
        self.store = store

    def reserve(self, resource_id: str, amount: int, idempotency_key: str) -> Result:
        return self._execute("reserve", idempotency_key, resource_id=resource_id, amount=amount)

    def commit(self, reservation_id: str, idempotency_key: str) -> Result:
        return self._execute("commit", idempotency_key, reservation_id=reservation_id)

    def cancel(self, reservation_id: str, idempotency_key: str) -> Result:
        return self._execute("cancel", idempotency_key, reservation_id=reservation_id)

    def _execute(self, op: Operation, key: str, **args: object) -> Result:
        with self.store.writer() as (conn, balance):
            model = Reserve if op == "reserve" else Finish
            command = model.model_validate(dict(idempotency_key=key, **args))
            request = encode(dict(operation=op, **args))
            prior = conn.execute(
                text("SELECT request,result FROM command_results WHERE request_key=:key"),
                dict(key=key),
            ).first()
            if prior:
                if prior[0] != request:
                    return Rejection(error="key_conflict")
                return decode(prior[1])
            result = self._apply(conn, op, command, balance.available)
            conn.execute(
                text(
                    "INSERT INTO command_results(request_key,request,result) "
                    "VALUES(:key,:req,:res)"
                ),
                dict(key=key, req=request, res=result.model_dump_json()),
            )
            return result

    def _apply(
        self, conn: Connection, op: Operation, command: Reserve | Finish, available: int
    ) -> Result:
        identity = self.store.identity
        resource = identity.genesis.resource_id
        event = next_event(conn, identity)
        if isinstance(command, Reserve):
            if command.resource_id != resource:
                return Rejection(error="unknown_resource")
            if command.amount > available:
                return Rejection(error="insufficient_rights")
            rid, amount, state = event.event_id, command.amount, Lifecycle.OPEN
        else:
            rid = command.reservation_id
            row = conn.execute(
                text("SELECT amount,state FROM reservations WHERE reservation_id=:id"),
                dict(id=rid),
            ).first()
            if not row:
                return Rejection(error="unknown_reservation")
            if row[1] != Lifecycle.OPEN:
                return Rejection(error="already_final")
            amount = row[0]
            state = Lifecycle.COMMITTED if op == "commit" else Lifecycle.CANCELLED
        move(conn, state, amount)
        append(conn, identity, event, op, rid, amount)
        if state == Lifecycle.OPEN:
            conn.execute(
                text(
                    "INSERT INTO reservations(reservation_id,amount,state) "
                    "VALUES(:id,:amount,'open')"
                ),
                dict(id=rid, amount=amount),
            )
        else:
            conn.execute(
                text("UPDATE reservations SET state=:state WHERE reservation_id=:id"),
                dict(id=rid, state=state.value),
            )
        return Reservation(
            reservation_id=rid,
            node_id=identity.grant.node_id,
            resource_id=resource,
            amount=amount,
            state=state,
        )


decode = TypeAdapter(Result).validate_json
