import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from controller.api import create_app
from controller.lab import Control, Lab
from simulator.network import Link


def test_private_stream_and_commands() -> None:
    with TestClient(create_app("local"), base_url="http://127.0.0.1") as client:
        assert client.post("/api/control", json={"op": "step"}).status_code == 401
        headers = {"authorization": "Bearer local"}
        profile = {"op": "link", "link": {"drop": ["receipt"], "loss": 0}}
        changed = client.post("/api/control", headers=headers, json=profile)
        assert changed.json()["links"][0]["drop"] == ["receipt"]
        assert (
            client.post(
                "/api/control", headers=headers, json={"op": "reserve", "amount": -1}
            ).status_code
            == 422
        )
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(
                "ws://127.0.0.1/stream", headers={"origin": "http://other"}
            ),
        ):
            pass
        with client.websocket_connect(
            "ws://127.0.0.1/stream", headers={"origin": "http://127.0.0.1"}
        ) as ws:
            ws.send_text("local")
            initial = ws.receive_json()
            assert initial["verdict"] == "VERIFIED"
            for op, status in [("crash", "UNKNOWN/STALE"), ("restart", "VERIFIED")]:
                response = client.post("/api/control", headers=headers, json={"op": op})
                assert response.json()["verdict"] == status
                assert ws.receive_json()["verdict"] == status


def test_controls() -> None:
    lab = Lab()
    try:
        lab.command(Control(op="step"))
        assert lab.state["paused"] and lab.state["queued"] > 0
        lab.command(Control(op="play"))
        assert not lab.sim.paused
        lab.command(Control(op="pause"))
        lab.command(Control(op="reserve", amount=7))
        a = lab.state["nodes"][0]
        assert not lab.state["converged"]
        hold = next(h for h in a["holds"] if h["amount"] == 7)
        lab.command(Control(op="cancel", reservation=hold["reservation_id"]))
        assert lab.state["nodes"][0]["available"] == a["available"] + 7
        lab.command(Control(op="link", link=Link(enabled=False)))
        lab.command(Control(op="prepare", amount=5))
        lab.command(Control(op="round"))
        lab.sim.resume()
        lab.sim.run()
        assert lab.snapshot()["transit"] == 5
        lab.command(Control(op="link", link=Link(duplicate=1.0)))
        lab.command(Control(op="round"))
        lab.command(Control(op="play"))
        lab.sim.run()
        assert lab.snapshot()["transit"] == 0
        moved = next(t for t in lab.snapshot()["transfers"] if t["sender"] == "A")
        assert moved["acknowledged"] and moved["accepted"]
    finally:
        lab.sim.close()
