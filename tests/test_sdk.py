import asyncio
import secrets

import httpx
import pytest
from pydantic import ValidationError

from backend.api.node import create_app
from backend.sdk import NodeClient, NodeError
from simulator.engine import Simulation
from simulator.network import Scenario


def test_sdk_against_real_node() -> None:
    async def exercise() -> None:
        with Simulation(Scenario(seed=12, grants={"A": 4, "B": 4}, actions=())) as sim:
            n = sim.nodes["A"]
            token = secrets.token_urlsafe()
            app = create_app(
                n.identity,
                n.store,
                n.reservations,
                token,
                n.transfers,
                journal=n.replica.journal,
            )
            async with NodeClient(8101, transport=httpx.ASGITransport(app=app)) as public:
                assert (await public.snapshot()).balance.available == 4
                with pytest.raises(NodeError) as denied:
                    await public.events()
                assert denied.value.status == 401
            async with NodeClient(
                8101, token, transport=httpx.ASGITransport(app=app)
            ) as client:
                held = await client.reserve("seat", 2, "r1")
                assert await client.reserve("seat", 2, "r1") == held
                with pytest.raises(NodeError) as conflict:
                    await client.reserve("seat", 1, "r1")
                assert conflict.value.status == 409 and conflict.value.detail == "key_conflict"
                await client.cancel(held.reservation_id, "cancel1")
                hold = await client.reserve("seat", 1, "r2")
                committed = await client.commit(hold.reservation_id, "commit1")
                assert await client.commit(hold.reservation_id, "commit1") == committed
                prepared = await client.prepare("seat", "B", 2, "send")
                assert await client.prepare("seat", "B", 2, "send") == prepared
                assert (
                    await client.transfer_status(prepared.transfer_id)
                ).state == "pending_ack"
                assert (await client.snapshot()).balance.available == 1
                assert (await client.replay()).projection.in_transit == 2
                assert len(await client.events()) == 5
                with pytest.raises(ValidationError):
                    await client.transfer_status("../node")
                with pytest.raises(ValidationError):
                    await client.reserve("seat", True, "invalid")

    asyncio.run(exercise())


def test_sdk_never_follows_redirects_or_retries() -> None:
    calls = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == "/v1/node":
            assert "authorization" not in request.headers
            return httpx.Response(307, headers={"Location": "http://127.0.0.1:8102/"})
        raise httpx.ReadTimeout("reply lost")

    async def exercise() -> None:
        async with NodeClient(
            8101, secrets.token_urlsafe(), transport=httpx.MockTransport(handle)
        ) as client:
            with pytest.raises(NodeError) as redirect:
                await client.snapshot()
            assert redirect.value.status == 307
            with pytest.raises(httpx.ReadTimeout):
                await client.reserve("seat", 1, "retry")
        assert calls == ["/v1/node", "/v1/reservations"]

    asyncio.run(exercise())
