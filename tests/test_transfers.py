import asyncio
import hashlib
import json
import multiprocessing
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import Connection, event, text

from backend.domain import Observation, Preparation, Reservation, Verdict
from backend.journal.local import encode
from backend.persistence import sqlite
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Rejection, Reservations
from backend.runtime.identity import Identity, provision_demo
from backend.transfers.delivery import Delivery
from backend.transfers.proof import InvalidProof, Proof
from backend.transfers.service import Transfers


def open_node(root: Path, node: str, init: bool = False) -> SQLiteStore:
    identity = Identity.load(root / "genesis.json", node, root / f"{node}.key")
    return SQLiteStore.open(root / node, identity, initialize=init)


@contextmanager
def cluster(root: Path, init: bool = False) -> Iterator[tuple[Transfers, Transfers, Transfers]]:
    if init:
        provision_demo(root)
    with ExitStack() as stack:
        a, b, c = [
            Transfers(stack.enter_context(closing(open_node(root, n, init)))) for n in "ABC"
        ]
        yield a, b, c


@pytest.fixture
def nodes(tmp_path: Path) -> Iterator[tuple[Transfers, Transfers, Transfers]]:
    with cluster(tmp_path / "lab", True) as trio:
        yield trio


def prepare(a: Transfers, dest: str = "B", amount: int = 4, key: str = "x") -> Preparation:
    result = a.prepare("seat", dest, amount, key)
    assert isinstance(result, Preparation)
    return result


def count(node: Transfers, table: str) -> int:
    with node.store.engine.connect() as conn:
        return int(conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())


def test_rejections(nodes: tuple[Transfers, Transfers, Transfers]) -> None:
    a, b, c = nodes
    for dest in ("A", "D"):
        assert a.prepare("seat", dest, 1, dest) == Rejection(error="invalid_destination")
    assert a.prepare("other", "B", 1, "other") == Rejection(error="unknown_resource")
    with pytest.raises(ValidationError):
        a.prepare("seat", "B", 0, "zero")
    first = prepare(a)
    assert prepare(a) == first
    assert a.prepare("seat", "C", 4, "x") == Rejection(error="key_conflict")
    assert Reservations(a.store).reserve("seat", 1, "x") == Rejection(error="key_conflict")
    assert a.prepare("seat", "C", 1, "y") == Rejection(error="insufficient_rights")
    assert count(a, "local_events") == 1
    with pytest.raises(InvalidProof):
        c.accept(a.certificate(first.transfer_id))
    assert count(c, "evidence") == 0


def test_duplicate_race(nodes: tuple[Transfers, Transfers, Transfers]) -> None:
    a, b, _ = nodes
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: prepare(a), range(8)))
        assert len(set(results)) == 1
        tid = results[0].transfer_id
        cert = a.certificate(tid)
        receipts = list(pool.map(b.accept, [cert] * 8))
        assert all(r == receipts[0] for r in receipts)
        list(pool.map(lambda r: a.acknowledge(tid, r), receipts))
    assert count(a, "local_events") == 2 and count(b, "local_events") == 1
    assert a.store.balance().available == 0 and b.store.balance().available == 8
    assert not a.pending()


def test_transfer_competes_with_reservation(
    nodes: tuple[Transfers, Transfers, Transfers],
) -> None:
    a, b, _ = nodes
    with ThreadPoolExecutor(2) as pool:
        debit = pool.submit(a.prepare, "seat", "B", 4, "transfer")
        hold = pool.submit(Reservations(a.store).reserve, "seat", 4, "hold")
        outcomes = (debit.result(), hold.result())
    assert outcomes.count(Rejection(error="insufficient_rights")) == 1
    assert a.store.balance().available == 0
    assert a.store.balance().reserved + 4 * len(a.pending()) == 4
    assert count(a, "local_events") == 1 and count(a, "command_results") == 2
    assert b.store.balance().available == 4


def test_migrate_active_reservation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "lab"
    provision_demo(root)
    migrate = sqlite.migrate
    with monkeypatch.context() as patch:
        patch.setattr(sqlite, "migrate", lambda conn: migrate(conn, "002"))
        with closing(open_node(root, "A", True)) as db:
            original = Reservations(db).reserve("seat", 3, "prior")
            assert isinstance(original, Reservation)
            with db.engine.connect() as conn:
                assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "002"
                first = conn.scalar(text("SELECT body FROM local_events"))
    with closing(open_node(root, "A")) as db, closing(open_node(root, "B", True)) as other:
        assert Reservations(db).reserve("seat", 3, "prior") == original
        assert db.balance().reserved == 3
        a, b = Transfers(db), Transfers(other)
        tid = prepare(a, amount=1).transfer_id
        cert = a.certificate(tid)
        assert cert.events[0] == first
        a.acknowledge(tid, b.accept(cert))
        assert not a.pending() and b.store.balance().available == 5
        result = Reservations(db).commit(original.reservation_id, "finish")
        assert isinstance(result, Reservation) and db.balance().consumed == 3


def test_ancestry_and_reordering(nodes: tuple[Transfers, Transfers, Transfers]) -> None:
    a, b, c = nodes
    opened = Reservations(a.store).reserve("seat", 1, "reserve")
    assert isinstance(opened, Reservation)
    Reservations(a.store).cancel(opened.reservation_id, "cancel")
    first = prepare(a, amount=1)
    second = prepare(a, amount=3, key="y")
    cert = a.certificate(second.transfer_id)
    with pytest.raises(InvalidProof):
        b.accept(Proof(events=cert.events[1:]))
    receipt = b.accept(cert)
    # The first preparation was included as evidence only.
    assert b.store.balance().available == 7
    with pytest.raises(InvalidProof):
        a.acknowledge(first.transfer_id, receipt)
    a.acknowledge(second.transfer_id, receipt)
    assert a.pending() == [first.transfer_id]
    a.acknowledge(first.transfer_id, b.accept(a.certificate(first.transfer_id)))
    for sender, destination, amount, key in [
        (b, c, 8, "next"),
        (c, a, 12, "return"),
        (a, b, 12, "again"),
    ]:
        tid = prepare(sender, destination.local, amount, key).transfer_id
        sender.acknowledge(tid, destination.accept(sender.certificate(tid)))
    assert [n.store.balance().available for n in nodes] == [0, 12, 0]


def altered(proof: Proof, node: Transfers, **changes: Any) -> Proof:
    body = json.loads(proof.events[-1])
    body.pop("event_hash")
    body.pop("signature")
    body.update(changes)
    digest = hashlib.sha256(encode(body).encode()).digest()
    body["event_hash"] = digest.hex()
    body["signature"] = node.identity.signing_key.sign(b"PARADOX/v1/event/" + digest).hex()
    return Proof(events=[*proof.events[:-1], encode(body)])


def test_forgery_and_conflicts(nodes: tuple[Transfers, Transfers, Transfers]) -> None:
    a, b, c = nodes
    tid = prepare(a).transfer_id
    cert = a.certificate(tid)
    original = json.loads(cert.events[-1])
    original["signature"] = "0" * 128
    for fake in [
        Proof(events=[encode(original)]),
        altered(cert, c),
        altered(cert, a, cluster_id="other"),
        altered(cert, a, resource_id="other"),
        altered(cert, a, origin_node_id="unknown"),
        altered(cert, a, origin_epoch=2),
        altered(cert, a, previous_hash="1" * 64),
        altered(cert, a, dependencies=["1" * 64]),
        altered(cert, a, payload={**original["payload"], "amount": 0}),
        altered(cert, a, payload={**original["payload"], "amount": True}),
    ]:
        with pytest.raises(InvalidProof):
            b.accept(fake)
    assert b.store.balance().available == 4 and count(b, "evidence") == 0
    receipt = b.accept(cert)
    with pytest.raises(InvalidProof):
        b.accept(altered(cert, a, payload={**original["payload"], "amount": 2}))
    payload = json.loads(receipt.events[-1])["payload"]
    for forged in [
        altered(receipt, c),
        altered(receipt, b, payload={**payload, "amount": 2}),
        altered(receipt, b, dependencies=[]),
        Proof(events=[receipt.events[-1]]),
    ]:
        with pytest.raises(InvalidProof):
            a.acknowledge(tid, forged)
    assert a.pending() == [tid] and count(a, "evidence") == 0
    a.acknowledge(tid, receipt)
    assert b.store.balance().available == 8


class Link:
    def __init__(self, target: Transfers, loss: str):
        self.target = target
        self.loss = loss

    async def send(self, destination: str, certificate: Proof) -> Proof:
        assert destination == self.target.local
        if self.loss == "certificate":
            raise TimeoutError
        reply = self.target.accept(certificate)
        assert self.target.accept(certificate) == reply
        if self.loss == "receipt":
            raise TimeoutError
        return reply


def test_loss_and_restart(tmp_path: Path) -> None:
    root = tmp_path / "lab"
    with cluster(root, True) as nodes:
        a, b, c = nodes
        transfer = prepare(a)
        tid = transfer.transfer_id
        cert = a.certificate(tid)
        for loss in ("certificate", "receipt"):
            with pytest.raises(TimeoutError):
                asyncio.run(Delivery(a, Link(b, loss)).once(tid))
            assert a.pending() == [tid]
            assert Reservations(a.store).reserve("seat", 1, loss) == Rejection(
                error="insufficient_rights"
            )
            accepted = frozenset({tid}) if loss == "receipt" else frozenset()
            cut = Observation(
                cluster_id="lab",
                resource_id="seat",
                balances=tuple(n.store.balance() for n in nodes),
                prepared=(transfer,),
                accepted=accepted,
                acknowledged=frozenset(),
                complete_fresh_cut=True,
            )
            assert cut.in_transit == (0 if accepted else 4)
            assert cut.check(a.identity.genesis) == Verdict.VERIFIED
        opened = Reservations(b.store).reserve("seat", 8, "use")
        assert isinstance(opened, Reservation)
    with cluster(root) as (a, b, c):
        assert a.certificate(tid) == cert
        asyncio.run(Delivery(a, Link(b, "none")).once(tid))
        assert not a.pending() and b.store.balance().available == 0
        assert b.store.balance().reserved == 8 and count(b, "imports") == 1


def crash(root: Path, stage: str, before: bool, tid: str, proof: Proof | None) -> None:
    store = open_node(root, "B" if stage == "accept" else "A")

    def interrupt(conn: Connection) -> None:
        os._exit(71)

    if before:
        event.listen(store.engine, "commit", interrupt)
    node = Transfers(store)
    if stage == "prepare":
        prepare(node)
    elif stage == "accept":
        assert proof
        node.accept(proof)
    else:
        assert proof
        node.acknowledge(tid, proof)
    os._exit(72)


@pytest.mark.parametrize("stage", ["prepare", "accept", "acknowledge"])
@pytest.mark.parametrize("before", [True, False])
def test_process_exit(tmp_path: Path, stage: str, before: bool) -> None:
    root = tmp_path / "lab"
    with cluster(root, True) as (a, b, _):
        tid = ""
        packet = None
        if stage != "prepare":
            tid = prepare(a).transfer_id
            packet = a.certificate(tid)
            if stage == "acknowledge":
                packet = b.accept(packet)
    proc = multiprocessing.get_context("spawn").Process(
        target=crash, args=(root, stage, before, tid, packet)
    )
    proc.start()
    proc.join(30)
    if proc.is_alive():
        proc.kill()
        proc.join()
        pytest.fail("worker timeout")
    assert proc.exitcode == (71 if before else 72)
    with cluster(root) as (a, b, _):
        exported = stage != "prepare" or not before
        imported = stage == "acknowledge" or (stage == "accept" and not before)
        acked = stage == "acknowledge" and not before
        assert count(a, "exports") == count(a, "command_results") == int(exported)
        assert count(b, "imports") == count(b, "local_events") == int(imported)
        assert count(a, "acknowledgements") == int(acked)
        assert count(a, "local_events") == int(exported) + int(acked)
        assert a.store.balance().available == (0 if exported else 4)
        assert b.store.balance().available == (8 if imported else 4)
        tid = prepare(a).transfer_id
        receipt = b.accept(a.certificate(tid))
        a.acknowledge(tid, receipt)
        assert not a.pending() and count(a, "local_events") == 2
        assert count(b, "local_events") == 1 and b.store.balance().available == 8
