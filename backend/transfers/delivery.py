"""Retry durable exports through the configured peer transport."""

import asyncio
import json
import logging
from typing import Protocol

import httpx
from sqlalchemy.exc import SQLAlchemyError

from backend.replication.protocol import Packet
from backend.transfers.proof import Proof
from backend.transfers.service import Transfers

log = logging.getLogger("paradox.transfers")


class Transport(Protocol):
    async def send(self, destination: str, certificate: Proof) -> Proof: ...


class Loopback:
    def __init__(self, ports: dict[str, int]):
        self.ports = ports

    async def _post(self, destination: str, route: str, body: dict[str, object]) -> bytes:
        if destination not in self.ports:
            raise ConnectionError("no route")
        url = f"http://127.0.0.1:{self.ports[destination]}/peer/{route}"
        async with asyncio.timeout(10), httpx.AsyncClient(trust_env=False, timeout=3) as client:
            response = await client.post(url, json=body)
            response.raise_for_status()
            return response.content

    async def send(self, destination: str, certificate: Proof) -> Proof:
        body = await self._post(destination, "accept", certificate.model_dump())
        return Proof.model_validate_json(body)

    async def exchange(self, packet: Packet) -> Packet:
        body = await self._post(packet.destination, "sync", packet.model_dump())
        return Packet.model_validate_json(body)


class Delivery:
    def __init__(self, transfers: Transfers, transport: Transport):
        self.transfers = transfers
        self.transport = transport

    async def once(self, tid: str) -> None:
        status = await asyncio.to_thread(self.transfers.status, tid)
        if status is None or status.state == "acknowledged":
            return
        certificate = await asyncio.to_thread(self.transfers.certificate, tid)
        receipt = await self.transport.send(status.destination, certificate)
        await asyncio.to_thread(self.transfers.acknowledge, tid, receipt)

    async def run(self) -> None:
        while True:
            try:
                for tid in await asyncio.to_thread(self.transfers.pending):
                    try:
                        await self.once(tid)
                    except (OSError, httpx.HTTPError, ValueError, SQLAlchemyError) as exc:
                        log.warning(
                            json.dumps(
                                dict(
                                    event="transfer_pending",
                                    transfer_id=tid,
                                    error=type(exc).__name__,
                                )
                            )
                        )
            except SQLAlchemyError:
                log.warning(json.dumps(dict(event="outbox_unavailable")))
            await asyncio.sleep(1)
