"""Dedicated container entry point. All peers use the same fault boundary."""

import asyncio
import sys
from pathlib import Path

import httpx
import uvicorn
from fastapi import Depends

from backend.api.node import authorization_check, create_app
from backend.journal.service import Journal
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Reservations
from backend.runtime.identity import Identity
from backend.transfers.delivery import Loopback
from backend.transfers.service import Transfers

ROOT = Path("/lab")


class FaultChannel(Loopback):
    def __init__(self, local: str, directory: Path = ROOT):
        super().__init__({})
        self.local = local
        self.directory = directory
        self.dropped = 0

    @property
    def phase(self) -> str:
        return (self.directory / "phase").read_text().strip()

    async def forward(self, destination: str, route: str, body: dict[str, object]) -> bytes:
        url = f"http://node{destination.lower()}:8080/peer/{route}"
        async with asyncio.timeout(10), httpx.AsyncClient(trust_env=False, timeout=3) as client:
            response = await client.post(url, json=body)
            response.raise_for_status()
            return response.content

    async def _post(self, destination: str, route: str, body: dict[str, object]) -> bytes:
        phase = self.phase
        if destination not in set("ABC") - {self.local} or phase not in (
            "hold",
            "duplicate",
            "healthy",
        ):
            raise ConnectionError("partition")
        if phase == "hold" and route == "accept":
            raise ConnectionError("certificate held")
        result = await self.forward(destination, route, body)
        if route == "accept" and phase == "duplicate":
            second = await self.forward(destination, route, body)
            if second != result:
                raise ValueError("receipt changed on duplicate")
            self.dropped += 2
            raise ConnectionError("lost both receipts")
        return result


def serve(name: str) -> None:
    identity = Identity.load(ROOT / "genesis.json", name, Path("/node.key"))
    home = Path("/store/node")
    store = SQLiteStore.open(home, identity, initialize=not home.exists())
    channel = FaultChannel(name)
    token = (ROOT / "token").read_text().strip()
    if not token:
        raise ValueError("Missing lab token")
    app = create_app(
        identity,
        store,
        Reservations(store),
        token,
        Transfers(store),
        channel,
        Journal(store),
        channel,
        tuple(n for n in "ABC" if n != name),
    )

    @app.get("/lab", dependencies=[Depends(authorization_check(token))])
    def telemetry() -> dict[str, str | int]:
        return dict(phase=channel.phase, dropped=channel.dropped)

    try:
        uvicorn.run(app, host="0.0.0.0", port=8080, proxy_headers=False, access_log=False)
    finally:
        store.close()


if __name__ == "__main__":
    serve(sys.argv[1])
