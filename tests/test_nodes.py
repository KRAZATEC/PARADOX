import asyncio
import json
import secrets
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import ExitStack, closing
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError

from backend.persistence import sqlite
from backend.persistence.sqlite import SQLiteStore
from backend.runtime.identity import BindingError, Identity, provision_demo
from backend.transfers.delivery import Loopback
from backend.transfers.proof import Proof


@pytest.fixture
def lab(tmp_path: Path) -> Path:
    directory = tmp_path / "test lab"
    provision_demo(directory)
    return directory


def load(lab: Path, node: str = "A") -> Identity:
    return Identity.load(lab / "genesis.json", node, lab / f"{node}.key")


def test_repeat_init_and_identity_binding(lab: Path) -> None:
    home = lab / "state"
    identity = load(lab)
    with closing(SQLiteStore.open(home, identity, initialize=True)) as store:
        assert store.balance().available == 4
    with closing(sqlite3.connect(home / "node.sqlite3")) as db:
        # A test-only persisted split detects accidental reseeding.
        db.execute("UPDATE balance SET available=3,reserved=1")
        db.commit()
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE identity SET node_id='B'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE balance SET available=-1")
    path = lab / "genesis.json"
    manifest = json.loads(path.read_text())
    manifest["nodes"].reverse()
    path.write_text(json.dumps(manifest))
    with closing(SQLiteStore.open(home, load(lab), initialize=True)) as store:
        assert store.balance().available == 3
        assert store.balance().reserved == 1
    with pytest.raises(BindingError):
        SQLiteStore.open(home, load(lab, "B"), initialize=True)
    manifest["nodes"][0]["amount"] = 2
    path.write_text(json.dumps(manifest))
    for initialize in (True, False):
        with pytest.raises(BindingError):
            SQLiteStore.open(home, load(lab), initialize=initialize)
    with closing(SQLiteStore.open(home, identity)) as store:
        assert store.balance().available == 3


def test_invalid_credentials(lab: Path) -> None:
    manifest = lab / "genesis.json"
    for node in ("B", "unknown"):
        with pytest.raises(BindingError):
            Identity.load(manifest, node, lab / "A.key")
    manifest.write_text('{"capacity":1,"capacity":2}')
    with pytest.raises(BindingError, match="duplicate"):
        load(lab)
    with pytest.raises(FileExistsError):
        provision_demo(lab)


def test_fail_closed(lab: Path) -> None:
    home = lab / "state"
    identity = load(lab)
    with pytest.raises(BindingError):
        SQLiteStore.open(home, identity)
    assert not home.exists()
    home.mkdir()
    with pytest.raises(BindingError):
        SQLiteStore.open(home, identity, initialize=True)
    path = home / "node.sqlite3"
    assert not path.exists()
    path.touch()
    with pytest.raises(SQLAlchemyError):
        SQLiteStore.open(home, identity, initialize=True)
    assert path.stat().st_size == 0


def test_interrupted_install_rolls_back(lab: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = lab / "state"
    install = sqlite.install

    def interrupt(conn: Connection, identity: Identity) -> None:
        install(conn, identity)
        raise RuntimeError("before commit")

    monkeypatch.setattr(sqlite, "install", interrupt)
    with pytest.raises(RuntimeError, match="before commit"):
        SQLiteStore.open(home, load(lab), initialize=True)
    with closing(sqlite3.connect(home / "node.sqlite3")) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []
    with pytest.raises(SQLAlchemyError):
        SQLiteStore.open(home, load(lab))


def test_missing_balance_cannot_reseed(lab: Path) -> None:
    home = lab / "state"
    identity = load(lab)
    SQLiteStore.open(home, identity, initialize=True).close()
    with closing(sqlite3.connect(home / "node.sqlite3")) as db:
        db.execute("DELETE FROM balance")
        db.commit()
    with pytest.raises(BindingError):
        SQLiteStore.open(home, identity, initialize=True)


def cli(lab: Path, node: str, command: str) -> list[str]:
    return [
        sys.executable,
        "-m",
        "backend.cli",
        command,
        "--home",
        str(lab / node),
        "--manifest",
        str(lab / "genesis.json"),
        "--node",
        node,
        "--key",
        str(lab / f"{node}.key"),
    ]


def stop(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=8)


def start(
    stack: ExitStack, lab: Path, node: str, *routes: str, port: int = 0
) -> tuple[subprocess.Popen[bytes], str]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))
        port = sock.getsockname()[1]
    process = subprocess.Popen([*cli(lab, node, "serve"), "--port", str(port), *routes])
    stack.callback(stop, process)
    return process, f"http://127.0.0.1:{port}"


def snapshot(
    client: httpx.Client, server: tuple[subprocess.Popen[bytes], str]
) -> dict[str, Any]:
    process, url = server
    deadline = time.monotonic() + 90
    last_error = ""
    while time.monotonic() < deadline:
        assert process.poll() is None
        try:
            ready = client.get(url + "/health").raise_for_status().json()
            result: dict[str, Any] = client.get(url + "/v1/node").raise_for_status().json()
            assert ready == {"status": "ready", "node_id": result["balance"]["node_id"]}
            return result
        except httpx.TransportError as exc:
            last_error = str(exc)
            time.sleep(0.1)
    pytest.fail(f"node {process.pid} at {url} readiness timed out: {last_error}")


def test_three_independent_processes(lab: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    token = secrets.token_urlsafe()
    monkeypatch.setenv("PARADOX_WRITE_TOKEN", token)
    for node in "ABC":
        subprocess.run(cli(lab, node, "init"), check=True, timeout=30)
    subprocess.run(cli(lab, "A", "init"), check=True, timeout=30)
    with ExitStack() as stack, httpx.Client(trust_env=False, timeout=3) as client:
        servers = {}
        first = {}
        for n in "ABC":
            servers[n] = start(stack, lab, n)
            first[n] = snapshot(client, servers[n])
        assert len({process.pid for process, _ in servers.values()}) == 3
        assert len({s["genesis_sha256"] for s in first.values()}) == 1
        for node, data in first.items():
            assert data["balance"] == dict(node_id=node, available=4, reserved=0, consumed=0)
            assert data["resource_id"] == "seat"
            with closing(sqlite3.connect(lab / node / "node.sqlite3")) as db:
                assert db.execute("SELECT node_id FROM identity").fetchall() == [(node,)]
                assert db.execute("SELECT available FROM balance").fetchall() == [(4,)]
        stop(servers["A"][0])
        for node in "BC":
            assert snapshot(client, servers[node]) == first[node]
        servers["A"] = start(stack, lab, "A")
        assert snapshot(client, servers["A"]) == first["A"]
        headers = {"Authorization": "Bearer " + token}

        def reserve(node: str, index: int) -> httpx.Response:
            return client.post(
                servers[node][1] + "/v1/reservations",
                headers=headers,
                json=dict(resource_id="seat", amount=1, idempotency_key=f"k{index}"),
            )

        # Exercise the disconnected reservation prefix without any peer transport.
        for node, count in zip("ABC", (4, 3, 4), strict=True):
            for i in range(count):
                assert reserve(node, i).status_code == 200
        assert reserve("A", 4).status_code == 409
        balances = [snapshot(client, servers[n])["balance"] for n in "ABC"]
        assert [b["available"] for b in balances] == [0, 1, 0]
        assert sum(b["reserved"] for b in balances) == 11
        assert all(b["available"] + b["reserved"] + b["consumed"] == 4 for b in balances)

        command = dict(resource_id="seat", destination="A", amount=1, idempotency_key="spare")
        url = servers["B"][1] + "/v1/transfers"
        assert client.post(url, json=command).status_code == 401
        prepared = client.post(url, json=command, headers=headers)
        assert prepared.status_code == 202
        tid = prepared.json()["transfer_id"]
        assert client.get(f"{url}/{tid}", headers=headers).json()["state"] == "pending_ack"
        assert reserve("B", 9).status_code == 409
        assert snapshot(client, servers["A"])["balance"]["available"] == 0
        # B has only its own reservation prefix and the preparation. Relay that signed
        # certificate twice over loopback and withhold both replies from the sender.
        events = client.get(servers["B"][1] + "/v1/journal/events", headers=headers).json()
        transport = Loopback({"A": int(servers["A"][1].rsplit(":", 1)[1])})
        proof = Proof(events=events)
        receipt = asyncio.run(transport.send("A", proof))
        assert asyncio.run(transport.send("A", proof)) == receipt
        assert snapshot(client, servers["A"])["balance"]["available"] == 1
        assert client.get(f"{url}/{tid}", headers=headers).json()["state"] == "pending_ack"
        assert reserve("B", 10).status_code == 409
        for process, _ in servers.values():
            stop(process)
        with ExitStack() as ports:
            sockets = {n: ports.enter_context(socket.socket()) for n in "ABC"}
            for sock in sockets.values():
                sock.bind(("127.0.0.1", 0))
            assigned = {n: s.getsockname()[1] for n, s in sockets.items()}
        # A and C can only learn about one another through B.
        for n, neighbors in zip("ABC", ("B", "AC", "B"), strict=True):
            routes = [arg for p in neighbors for arg in ("--peer", f"{p}={assigned[p]}")]
            servers[n] = start(stack, lab, n, *routes, port=assigned[n])
            snapshot(client, servers[n])
        assert snapshot(client, servers["B"])["balance"]["available"] == 0
        url = servers["B"][1] + "/v1/transfers"
        assert client.post(url, json=command, headers=headers).json() == prepared.json()
        deadline = time.monotonic() + 15
        while client.get(f"{url}/{tid}", headers=headers).json()["state"] != "acknowledged":
            assert time.monotonic() < deadline
            time.sleep(0.1)
        balances = [snapshot(client, servers[n])["balance"] for n in "ABC"]
        assert [b["available"] for b in balances] == [1, 0, 0]
        assert sum(b["reserved"] + b["available"] for b in balances) == 12
        for name, server in servers.items():
            response = client.get(server[1] + "/v1/journal/replay", headers=headers)
            report = response.raise_for_status().json()
            assert report["local_mismatches"] == [] and report["waiting"] == {}
            assert report["global_status"] == "UNKNOWN/STALE"
            projected = {row["node_id"]: row for row in report["projection"]["balances"]}
            assert projected[name] == balances["ABC".index(name)]

        deadline = time.monotonic() + 30
        while True:
            reports = [
                client.get(url + "/v1/journal/replay", headers=headers).json()
                for _, url in servers.values()
            ]
            report = reports[0]
            if all(
                r["projection"]["sequences"] == {"A": 5, "B": 5, "C": 4}
                and r["projection"] == report["projection"]
                and not r["waiting"]
                and not r["local_mismatches"]
                and not r["quarantined"]
                for r in reports
            ):
                break
            assert time.monotonic() < deadline
            time.sleep(0.2)
        assert report["projection"]["balances"] == balances
        assert report["projection"]["in_transit"] == 0
        assert report["global_status"] == "UNKNOWN/STALE"
        assert snapshot(client, servers["C"])["balance"] == balances[2]
