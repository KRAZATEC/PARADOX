import hashlib
import json
import random
import secrets
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from backend.api.node import create_app
from backend.domain import Preparation, Reservation, Verdict
from backend.journal.local import encode
from backend.journal.service import CorruptHistory, Journal
from backend.persistence import sqlite
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Reservations
from backend.runtime.identity import Identity, provision_demo
from backend.transfers.proof import InvalidProof, Proof
from backend.transfers.service import Transfers


def node(root: Path, name: str, init: bool = False) -> SQLiteStore:
    identity = Identity.load(root / "genesis.json", name, root / f"{name}.key")
    return SQLiteStore.open(root / name, identity, initialize=init)


Nodes = tuple[SQLiteStore, SQLiteStore, SQLiteStore]


@pytest.fixture
def nodes(tmp_path: Path) -> Iterator[Nodes]:
    root = tmp_path / "lab"
    provision_demo(root)
    with ExitStack() as stack:
        a, b, c = [stack.enter_context(closing(node(root, n, True))) for n in "ABC"]
        yield a, b, c


def sign(store: SQLiteStore, raw: str, **changes: Any) -> str:
    data = json.loads(raw)
    data.pop("signature")
    data.pop("event_hash")
    data.update(changes)
    digest = hashlib.sha256(encode(data).encode()).digest()
    data["event_hash"] = digest.hex()
    data["signature"] = store.identity.signing_key.sign(b"PARADOX/v1/event/" + digest).hex()
    return encode(data)


def hold(store: SQLiteStore, k: str = "r") -> str:
    reservation = Reservations(store).reserve("seat", 1, k)
    assert isinstance(reservation, Reservation)
    return reservation.reservation_id


def export(store: SQLiteStore, dest: str = "B") -> str:
    result = Transfers(store).prepare("seat", dest, 2, "t")
    assert isinstance(result, Preparation)
    return result.transfer_id


def test_restart_and_gap(nodes: Nodes, tmp_path: Path) -> None:
    a, b, _ = nodes
    rid = hold(a)
    Reservations(a).commit(rid, "finish")
    first, last = Journal(a).events()
    journal = Journal(b)
    pending = journal.ingest([last, last])
    assert pending.waiting == {json.loads(last)["event_id"]: [rid]}
    assert pending.projection.order == ()
    b.close()
    with closing(node(tmp_path / "lab", "B")) as reopened:
        journal = Journal(reopened)
        assert journal.replay() == pending
        result = journal.ingest([first])
        assert not result.waiting and result.projection.balances[0] == a.balance()
        assert journal.ingest([last, first]) == result
        assert journal.events() == [first, last]
        assert result.global_status == Verdict.UNKNOWN
        assert reopened.balance().available == 4


def test_mixed_history_deterministic(nodes: Nodes) -> None:
    a, b, c = nodes
    Reservations(a).cancel(hold(a), "cancel")
    Reservations(b).commit(hold(b), "commit")
    hold(c)
    tid = export(a)
    receipt = Transfers(b).accept(Transfers(a).certificate(tid))
    Transfers(a).acknowledge(tid, receipt)
    outgoing = export(b, "C")
    Transfers(c).accept(Transfers(b).certificate(outgoing))
    assert Journal(b).replay().projection.in_transit == 2
    histories = [raw for db in nodes for raw in Journal(db).events()]
    reports = []
    for i, db in enumerate(nodes):
        random.Random(i).shuffle(histories)
        j = Journal(db)
        result = j.ingest(histories)
        assert not result.waiting and not result.local_mismatches and not result.quarantined
        assert result.projection.balances == tuple(n.balance() for n in nodes)
        assert result.projection.in_transit == 0
        assert set(result.projection.accepted) == {tid, outgoing}
        assert set(result.projection.acknowledged) == {tid}
        assert j.replay() == result
        reports.append(result.model_dump_json())
    assert len(set(reports)) == 1
    assert Transfers(b).pending() == [outgoing]


def test_causal_credit_isolation(nodes: Nodes) -> None:
    a, b, c = nodes
    tid = export(a)
    cert = Transfers(a).certificate(tid)
    before = b.balance()
    projection = Journal(b).ingest(cert.events).projection
    assert projection.in_transit == 2 and b.balance() == before
    receipt = Transfers(b).accept(cert)
    journal = Journal(c)
    result = journal.ingest([receipt.events[-1]])
    assert list(result.waiting.values()) == [[tid]]
    result = journal.ingest(cert.events)
    assert not result.waiting and result.projection.in_transit == 0
    assert result.projection.balances[1].available == 6
    assert c.balance().available == 4 and b.balance().available == 6
    assert not Journal(b).replay().local_mismatches
    assert Transfers(a).pending() == [tid]


def test_transfer_promotes_waiting_events(nodes: Nodes) -> None:
    a, b, _ = nodes
    tid = export(a)
    hold(a)
    cert = Transfers(a).certificate(tid)
    journal = Journal(b)
    assert journal.ingest([Journal(a).events()[-1]]).waiting
    Transfers(b).accept(cert)
    result = journal.replay()
    assert not result.waiting and result.projection.sequences == {"A": 2, "B": 1, "C": 0}
    assert result.projection.balances[0] == a.balance()
    with b.engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM buffered_events")) == 0


def test_conflict_quarantine(nodes: Nodes, tmp_path: Path) -> None:
    a, b, c = nodes
    tid = export(a)
    raw = Journal(a).events()[0]
    other = sign(a, raw, payload=dict(transfer_id=tid, destination="B", amount=1))
    journal = Journal(b)
    original = journal.ingest([raw])
    with pytest.raises(InvalidProof):
        Transfers(b).accept(Proof(events=[other]))
    assert b.balance().available == 4
    assert journal.audit()[0].reason == "identity_conflict"
    result = journal.ingest([other, other])
    assert result.quarantined == 1 and result.projection == original.projection
    assert journal.events() == [raw]
    with pytest.raises(IntegrityError), b.engine.begin() as conn:
        conn.execute(text("DELETE FROM quarantine"))
    b.close()
    with closing(node(tmp_path / "lab", "B")) as db:
        assert Journal(db).audit()[0].body == other
        Transfers(db).accept(Proof(events=[raw]))
        assert db.balance().available == 6
    assert Journal(a).ingest([other]).quarantined == 1
    assert Journal(c).ingest([sign(c, raw)]).quarantined == 1


def test_invalid_transitions_and_hashes(nodes: Nodes) -> None:
    a, b, c = nodes
    rid = hold(a)
    Reservations(a).commit(rid, "c")
    hold(a, "second")
    first, second, third = Journal(a).events()
    eid = json.loads(second)["event_id"]
    again = sign(
        a,
        third,
        event_type="cancel",
        payload=dict(reservation_id=rid, amount=1),
        dependencies=sorted([rid, eid]),
    )
    bad = sign(a, second, previous_hash="f" * 64)
    oversized = sign(a, first, payload=dict(reservation_id=rid, amount=5))
    j = Journal(b)
    report = j.ingest(["bad", first + " ", oversized])
    assert report.quarantined == 3 and not report.projection.order
    report = j.ingest([first, bad])
    assert report.projection.order == (rid,) and report.quarantined == 4
    report = j.ingest([second, again])
    assert report.quarantined == 5 and report.projection.balances[0].consumed == 1
    assert not j.ingest([third]).waiting
    assert j.replay().projection.balances[0] == a.balance()
    assert Journal(c).ingest([third, sign(a, third, previous_hash="a" * 64)]).quarantined == 1


def test_cycles(nodes: Nodes) -> None:
    a, b, c = nodes
    ra, rb = hold(a), hold(b)

    def circular(db: SQLiteStore, tid: str) -> str:
        return sign(
            db,
            Journal(db).events()[0],
            event_type="accept",
            dependencies=[tid],
            payload=dict(transfer_id=tid, amount=1),
        )

    result = Journal(c).ingest([circular(a, rb), circular(b, ra)])
    assert result.quarantined == 2 and not result.waiting and not result.projection.order


def test_concurrent_delivery(nodes: Nodes) -> None:
    a, b, _ = nodes
    for i in range(4):
        hold(a, str(i))
    records = Journal(a).events()
    j = Journal(b)
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda raw: j.ingest([raw]), list(reversed(records)) * 3))
    assert j.events() == records
    assert j.replay().quarantined == 0 and b.balance().available == 4


def test_mismatch_and_corrupt_index(nodes: Nodes) -> None:
    a, _, _ = nodes
    hold(a)
    with a.engine.begin() as conn:
        conn.execute(text("UPDATE balance SET reserved=0,available=4"))
        conn.execute(text("UPDATE reservations SET state='cancelled'"))
    assert Journal(a).replay().local_mismatches == ("balance", "reservations")
    assert a.balance().available == 4
    with a.engine.begin() as conn:
        conn.execute(text("INSERT INTO local_events VALUES(2,'fake','fake','{}')"))
    with pytest.raises(CorruptHistory):
        Journal(a).replay()


def test_upgrade_003(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "lab"
    provision_demo(root)
    migrate = sqlite.migrate
    with monkeypatch.context() as patch:
        patch.setattr(sqlite, "migrate", lambda conn: migrate(conn, "003"))
        with closing(node(root, "A", True)) as db:
            hold(db)
            tid = export(db)
            cert = Transfers(db).certificate(tid)
    with closing(node(root, "A")) as db:
        assert Transfers(db).certificate(tid) == cert and Transfers(db).pending() == [tid]
        assert Journal(db).replay().projection.balances[0] == db.balance()


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_api(nodes: Nodes, anyio_backend: str) -> None:
    a, b, _ = nodes
    hold(a)
    token = secrets.token_urlsafe()
    app = create_app(b.identity, b, token=token, journal=Journal(b))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://node") as client:
        base = "/v1/journal"
        assert (await client.get(base + "/events")).status_code == 401
        assert (await client.post(base + "/ingest", json=[])).status_code == 401
        client.headers.update({"Authorization": "Bearer " + token})
        records = Journal(a).events()
        result = await client.post(base + "/ingest", json=records + ["bad"])
        assert result.status_code == 200
        assert (await client.get(base + "/replay")).json() == result.json()
        assert (await client.get(base + "/events")).json() == records
        assert (await client.get(base + "/quarantine")).json()[0]["body"] == "bad"
        assert b.balance().available == 4
