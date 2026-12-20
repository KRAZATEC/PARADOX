"""Node-local observations, authenticated commands and signed peer imports."""

import asyncio
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, suppress
from typing import Protocol

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.domain import Balance, Identifier, Preparation, Reservation, Value
from backend.journal.service import AuditEntry, CorruptHistory, Journal, Report
from backend.replication.protocol import Exchange, InvalidPacket, Packet, Replica
from backend.reservations.service import Key, Rejection, Reservations, Reserve, Result
from backend.runtime.identity import BindingError, Identity
from backend.transfers.delivery import Delivery, Transport
from backend.transfers.proof import InvalidProof, Proof
from backend.transfers.service import Prepare, Status, Transfers


class Reader(Protocol):
    def balance(self) -> Balance: ...


class Snapshot(Value):
    cluster_id: str
    resource_id: str
    genesis_sha256: str
    origin_epoch: int
    balance: Balance


def create_app(
    identity: Identity,
    reader: Reader,
    commands: Reservations | None = None,
    token: str | None = None,
    transfers: Transfers | None = None,
    transport: Transport | None = None,
    journal: Journal | None = None,
    exchange: Exchange | None = None,
    peers: tuple[str, ...] = (),
) -> FastAPI:
    replica = Replica(journal) if journal is not None else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        tasks = []
        if token and transfers and transport:
            tasks.append(asyncio.create_task(Delivery(transfers, transport).run()))
        if token and replica and exchange and peers:
            tasks.append(asyncio.create_task(replica.run(peers, exchange)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="PARADOX node", version="1.0.0-rc.1", lifespan=lifespan)

    @app.post("/peer/sync")
    def sync(packet: Packet) -> Packet:
        if not token or replica is None:
            raise HTTPException(403, "peer exchange disabled")
        try:
            return replica.respond(packet)
        except InvalidPacket as exc:
            raise HTTPException(400, "invalid sync packet") from exc

    @app.exception_handler(SQLAlchemyError)
    @app.exception_handler(CorruptHistory)
    @app.exception_handler(BindingError)
    async def unavailable(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "local state unavailable"})

    @app.get("/v1/node")
    def node() -> Snapshot:
        try:
            balance = reader.balance()
            if balance.node_id != identity.grant.node_id:
                raise ValueError("wrong authority")
        except (SQLAlchemyError, ValueError) as exc:
            raise HTTPException(503, "local state unavailable") from exc
        return Snapshot(
            cluster_id=identity.genesis.cluster_id,
            resource_id=identity.genesis.resource_id,
            genesis_sha256=identity.digest,
            origin_epoch=1,
            balance=balance,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ready", "node_id": node().balance.node_id}

    if commands is not None:
        app.include_router(reservation_routes(commands, token))
    if transfers is not None:
        app.include_router(transfer_routes(transfers, token))
    if journal is not None:
        app.include_router(journal_routes(journal, token))
    return app


def authorization_check(token: str | None) -> Callable[[str], None]:
    def authorize(authorization: str = Header(default="")) -> None:
        if not token:
            raise HTTPException(403, "writes disabled")
        if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
            raise HTTPException(
                401, "invalid credentials", headers={"WWW-Authenticate": "Bearer"}
            )

    return authorize


def journal_routes(journal: Journal, token: str | None) -> APIRouter:
    router = APIRouter(prefix="/v1/journal", dependencies=[Depends(authorization_check(token))])

    @router.get("/events")
    def events() -> list[str]:
        return journal.events()

    @router.get("/replay")
    def replay() -> Report:
        return journal.replay()

    @router.get("/quarantine")
    def audit() -> list[AuditEntry]:
        return journal.audit()

    @router.post("/ingest")
    def ingest(events: list[str]) -> Report:
        return journal.ingest(events)

    return router


def transfer_routes(transfers: Transfers, token: str | None) -> APIRouter:
    router = APIRouter()
    auth = Depends(authorization_check(token))

    @router.post("/v1/transfers", dependencies=[auth], status_code=202)
    def prepare(body: Prepare) -> Preparation:
        result = transfers.prepare(
            body.resource_id, body.destination, body.amount, body.idempotency_key
        )
        if isinstance(result, Rejection):
            raise HTTPException(
                404 if result.error == "unknown_resource" else 409, result.error
            )
        return result

    @router.get("/v1/transfers/{transfer_id}", dependencies=[auth])
    def status(transfer_id: Identifier) -> Status:
        result = transfers.status(transfer_id)
        if result is None:
            raise HTTPException(404, "unknown_transfer")
        return result

    @router.post("/peer/accept")
    def accept(proof: Proof) -> Proof:
        if not token:
            raise HTTPException(403, "writes disabled")
        try:
            return transfers.accept(proof)
        except InvalidProof as exc:
            raise HTTPException(400, "invalid transfer proof") from exc

    return router


def reservation_routes(commands: Reservations, token: str | None) -> APIRouter:
    router = APIRouter(
        prefix="/v1/reservations", dependencies=[Depends(authorization_check(token))]
    )

    def response(result: Result) -> Reservation:
        if isinstance(result, Rejection):
            raise HTTPException(
                404 if result.error.startswith("unknown_") else 409, result.error
            )
        return result

    @router.post("")
    def reserve(body: Reserve) -> Reservation:
        return response(commands.reserve(body.resource_id, body.amount, body.idempotency_key))

    @router.post("/{reservation_id}/commit")
    def commit(reservation_id: Identifier, body: Key) -> Reservation:
        return response(commands.commit(reservation_id, body.idempotency_key))

    @router.post("/{reservation_id}/cancel")
    def cancel(reservation_id: Identifier, body: Key) -> Reservation:
        return response(commands.cancel(reservation_id, body.idempotency_key))

    return router
