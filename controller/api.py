"""Loopback-only, single-worker HTTP and WebSocket controller."""

import asyncio
import json
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from benchmarks.config import Experiment
from benchmarks.runner import run
from controller.lab import Control, Lab, experiment

ROOT = Path(__file__).resolve().parents[1]


class Trial(BaseModel):
    seed: int = Field(strict=True, ge=0, le=999999)
    capacity: int = Field(strict=True, ge=3, le=10000)
    alpha_percent: int = Field(strict=True, ge=1, le=100)


def compare(t: Trial) -> dict[str, Any]:
    config = json.loads((ROOT / "benchmarks/paired.json").read_bytes())
    config.update(capacity=t.capacity, seeds=[t.seed], alpha_percent=t.alpha_percent)
    exp = Experiment.model_validate_json(json.dumps(config))
    folder = ROOT / "data" / ("lab-" + secrets.token_hex(8))
    rows = run(exp, folder)
    return dict(rows=rows, csv=(folder / "results.csv").read_text(), directory=folder.name)


def create_app(token: str) -> FastAPI:
    if not token:
        raise ValueError("Token required")
    lab: Lab
    running = False
    replaying = False

    async def drive() -> None:
        while True:
            await asyncio.sleep(0.35)
            if not lab.sim.paused:
                lab.advance()
                lab.state = lab.snapshot()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        nonlocal lab
        lab = Lab()
        task = asyncio.create_task(drive())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            lab.sim.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])

    def auth(authorization: Annotated[str, Header()] = "") -> None:
        if not secrets.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "Access denied")

    @app.post("/api/control", dependencies=[Depends(auth)])
    async def command(c: Control) -> dict[str, Any]:
        try:
            lab.command(c)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return lab.state

    @app.post("/api/replay", dependencies=[Depends(auth)])
    async def replay() -> dict[str, Any]:
        nonlocal replaying
        if replaying:
            raise HTTPException(409, "Replay already running")
        replaying = True
        try:
            return await asyncio.to_thread(lab.tape.freeze().verify, experiment)
        finally:
            replaying = False

    @app.post("/api/compare", dependencies=[Depends(auth)])
    async def bench(t: Trial) -> dict[str, Any]:
        nonlocal running
        if running:
            raise HTTPException(409, "Experiment already running")
        running = True
        try:
            return await asyncio.to_thread(compare, t)
        finally:
            running = False

    @app.websocket("/stream")
    async def stream(ws: WebSocket) -> None:
        if ws.headers.get("origin") != "http://" + ws.headers["host"]:
            await ws.close()
            return
        await ws.accept()
        try:
            key = await asyncio.wait_for(ws.receive_text(), 5)
            if not secrets.compare_digest(key.encode(), token.encode()):
                await ws.close(code=1008)
                return
            previous = None
            idle = 0
            while True:
                if previous is not lab.state:
                    previous = lab.state
                    await ws.send_json(previous)
                    idle = 0
                elif idle >= 10:
                    await ws.send_json(None)
                    idle = 0
                idle += 1
                await asyncio.sleep(0.1)
        except (WebSocketDisconnect, TimeoutError):
            return

    dist = ROOT / "frontend/dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
