"""Check an installed wheel using isolated Python and a live loopback server."""

import asyncio
import secrets
import socket
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

from backend.api.node import create_app
from backend.journal.service import Journal
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Reservations
from backend.runtime.identity import Identity
from backend.sdk import NodeClient, NodeError
from backend.transfers.service import Transfers


async def exercise(port: int, token: str) -> None:
    async with NodeClient(port, token) as client:
        for _ in range(160):
            try:
                state = await client.snapshot()
                break
            except httpx.ConnectError:
                await asyncio.sleep(0.25)
        else:
            raise TimeoutError("node startup")
        if state.balance.available != 4:
            raise RuntimeError("unexpected genesis")
        hold = await client.reserve("seat", 1, "first")
        if hold != await client.reserve("seat", 1, "first"):
            raise RuntimeError("retry mismatch")
        try:
            await client.reserve("seat", 2, "first")
        except NodeError as error:
            if error.status != 409:
                raise
        else:
            raise RuntimeError("missing conflict")
        await client.commit(hold.reservation_id, "commit")
        other = await client.reserve("seat", 1, "other")
        await client.cancel(other.reservation_id, "cancel")
        move = await client.prepare("seat", "B", 1, "export")
        status = await client.transfer_status(move.transfer_id)
        report = await client.replay()
        final = (await client.snapshot()).balance
        if (
            status.state != "pending_ack"
            or report.local_mismatches
            or report.projection.in_transit != 1
            or len(await client.events()) != 5
            or (final.available, final.reserved, final.consumed) != (2, 0, 1)
        ):
            raise RuntimeError("unexpected final state")
        print("Wheel smoke passed", final.model_dump(), status.state)


async def serve(lab: Path) -> None:
    identity = Identity.load(lab / "genesis.json", "A", lab / "A.key")
    token = secrets.token_urlsafe(32)
    with closing(SQLiteStore.open(lab / "A", identity)) as store, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        app = create_app(
            identity,
            store,
            Reservations(store),
            token,
            Transfers(store),
            journal=Journal(store),
        )
        server = uvicorn.Server(uvicorn.Config(app, access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            await exercise(sock.getsockname()[1], token)
        finally:
            server.should_exit = True
            await task


def main() -> None:
    with TemporaryDirectory() as work:
        lab = Path(work) / "lab"
        cli = [sys.executable, "-I", "-m", "backend.cli"]
        subprocess.run([*cli, "demo", str(lab)], check=True)
        node = [
            "--node",
            "A",
            "--home",
            str(lab / "A"),
            "--manifest",
            str(lab / "genesis.json"),
            "--key",
            str(lab / "A.key"),
        ]
        subprocess.run([*cli, "init", *node], check=True)
        asyncio.run(serve(lab))


if __name__ == "__main__":
    main()
