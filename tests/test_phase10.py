import asyncio
from pathlib import Path

import pytest

from controller.lab import Control, Lab, experiment
from integration.node import FaultChannel
from simulator.network import Link


def test_replay_isolated_and_detects_first_divergence() -> None:
    lab = Lab()
    try:
        lab.command(Control(op="reserve", amount=3))
        lab.command(Control(op="link", link=Link(enabled=False)))
        lab.command(Control(op="prepare", amount=1))
        lab.command(Control(op="crash"))
        lab.command(Control(op="restart"))
        lab.command(Control(op="step"))
        lab.advance()
        frozen = lab.tape.freeze()
        lab.command(Control(op="reserve", node="B"))
        before = lab.snapshot()
        replay = frozen.verify(experiment)
        assert replay["mismatch"] is None
        assert replay["frames"][4]["offline"] == ["A"]
        assert replay["frames"][3]["transit"] == 1
        assert len(replay["frames"]) == 8
        assert lab.snapshot() == before
        frozen.expected[2] = "wrong"
        assert frozen.verify(experiment)["mismatch"] == 2
    finally:
        lab.sim.close()


def test_incremental_snapshots_match_reconstruction() -> None:
    lab = Lab()
    try:
        lab.command(Control(op="prepare", amount=3))
        lab.command(Control(op="round"))
        while lab.sim.clock.queue:
            lab.advance()
            cached = lab.snapshot()
            if lab.sim.network.trace[-1].get("kind") in ("certificate", "receipt", "batch"):
                lab.revisions.clear()
                assert lab.snapshot() == cached
                assert cached["converged"] == lab.sim.converged()
        assert lab.snapshot()["transit"] == 0
        assert all(t["acknowledged"] for t in lab.snapshot()["transfers"])
    finally:
        lab.sim.close()


def test_transport_gate(tmp_path: Path) -> None:
    calls = []

    class Capture(FaultChannel):
        async def forward(self, destination: str, route: str, body: dict[str, object]) -> bytes:
            calls.append((destination, route, body))
            return b"receipt"

    net = Capture("B", tmp_path)
    phase = tmp_path / "phase"
    for mode, route in (("isolated", "sync"), ("isolated", "accept"), ("hold", "accept")):
        phase.write_text(mode)
        with pytest.raises(ConnectionError):
            asyncio.run(net._post("A", route, {}))
    assert not calls
    phase.write_text("duplicate")
    with pytest.raises(ConnectionError):
        asyncio.run(net._post("A", "accept", {"id": 1}))
    assert calls == [("A", "accept", {"id": 1})] * 2 and net.dropped == 2
    phase.write_text("healthy")
    assert asyncio.run(net._post("A", "accept", {})) == b"receipt"
