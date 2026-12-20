import hashlib
import json
import multiprocessing
import os
import secrets
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from httpx import ASGITransport, AsyncClient
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError
from sqlalchemy import Connection, event, text
from sqlalchemy.exc import IntegrityError, OperationalError

from backend.api.node import create_app
from backend.domain import Lifecycle, Reservation
from backend.persistence import sqlite
from backend.persistence.sqlite import SQLiteStore
from backend.reservations.service import Rejection, Reservations, Result
from backend.runtime.identity import BindingError, Identity, provision_demo


def open_store(root: Path, init: bool = False) -> SQLiteStore:
    if init:
        provision_demo(root / "lab")
    identity = Identity.load(root / "lab/genesis.json", "A", root / "lab/A.key")
    return SQLiteStore.open(root / "state", identity, initialize=init)


@pytest.fixture
def store(tmp_path: Path) -> Iterator[SQLiteStore]:
    with closing(open_store(tmp_path, True)) as db:
        yield db


def counts(store: SQLiteStore) -> tuple[int, ...]:
    with store.engine.connect() as conn:
        return tuple(
            conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
            for table in ("local_events", "reservations", "command_results")
        )


def opened(result: Result) -> str:
    assert isinstance(result, Reservation) and result.state == Lifecycle.OPEN
    return result.reservation_id


def test_idempotency(store: SQLiteStore, tmp_path: Path) -> None:
    api = Reservations(store)
    initial = api.reserve("seat", 4, "one")
    rid = opened(initial)
    rejected = api.reserve("seat", 1, "two")
    assert rejected == Rejection(error="insufficient_rights")
    assert api.reserve("seat", 3, "one") == Rejection(error="key_conflict")
    assert api.commit(rid, "one") == Rejection(error="key_conflict")
    cancelled = api.cancel(rid, "three")
    assert isinstance(cancelled, Reservation) and cancelled.state == Lifecycle.CANCELLED
    assert api.commit(rid, "four") == Rejection(error="already_final")
    assert api.cancel(rid, "five") == Rejection(error="already_final")
    store.close()
    with closing(open_store(tmp_path)) as reopened:
        api = Reservations(reopened)
        assert api.reserve("seat", 4, "one") == initial
        assert api.cancel(rid, "three") == cancelled
        assert api.reserve("seat", 1, "two") == rejected
        assert counts(reopened) == (2, 1, 5)
        assert reopened.balance().available == 4


def test_local_chain(store: SQLiteStore) -> None:
    service = Reservations(store)
    first = opened(service.reserve("seat", 2, "a"))
    second = opened(service.reserve("seat", 1, "b"))
    result = service.commit(first, "c")
    assert isinstance(result, Reservation) and result.state == Lifecycle.COMMITTED
    assert service.commit(first, "c") == result
    assert service.cancel(first, "d") == Rejection(error="already_final")
    assert store.balance().consumed == 2
    with store.engine.connect() as conn:
        rows = list(
            conn.scalars(text("SELECT body FROM local_events ORDER BY origin_sequence"))
        )
        with pytest.raises(IntegrityError):
            conn.execute(text("UPDATE local_events SET body='invalid'"))
    assert len(rows) == 3
    previous = "0" * 64
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(store.identity.grant.public_key))
    for seq, raw in enumerate(rows, 1):
        record = json.loads(raw)
        assert record["origin_sequence"] == seq and record["previous_hash"] == previous
        assert record["dependencies"] == [[], [first], sorted([first, second])][seq - 1]
        signature = bytes.fromhex(record.pop("signature"))
        previous = record.pop("event_hash")
        encoded = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        assert hashlib.sha256(encoded).hexdigest() == previous
        key.verify(signature, b"PARADOX/v1/event/" + bytes.fromhex(previous))
        with pytest.raises(InvalidSignature):
            key.verify(
                signature, b"PARADOX/v1/event/" + hashlib.sha256(encoded + b"x").digest()
            )


@pytest.mark.parametrize("shared", [True, False])
def test_concurrent_reserve(store: SQLiteStore, shared: bool) -> None:
    api = Reservations(store)
    barrier = Barrier(12)

    def run(index: int) -> Result:
        barrier.wait(timeout=15)
        return api.reserve("seat", 1, "same" if shared else str(index))

    with ThreadPoolExecutor(12) as pool:
        replies = list(pool.map(run, range(12)))
    ids = {r.reservation_id for r in replies if isinstance(r, Reservation)}
    assert len(ids) == (1 if shared else 4)
    assert replies.count(Rejection(error="insufficient_rights")) == (0 if shared else 8)
    assert counts(store) == (len(ids), len(ids), 1 if shared else 12)
    assert store.balance().available == 4 - len(ids)


def test_finish_race(store: SQLiteStore) -> None:
    service = Reservations(store)
    rid = opened(service.reserve("seat", 3, "a"))
    barrier = Barrier(2)

    def compete(commit: bool) -> Result:
        barrier.wait(timeout=10)
        return service.commit(rid, "b") if commit else service.cancel(rid, "c")

    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(compete, [True, False]))
    assert replies.count(Rejection(error="already_final")) == 1
    balance = store.balance()
    assert balance.reserved == 0 and balance.total == 4
    assert balance.consumed == (3 if isinstance(replies[0], Reservation) else 0)
    assert counts(store) == (2, 1, 3)


def attempt(store: SQLiteStore, op: str, rid: str) -> Reservation:
    service = Reservations(store)
    if op == "reserve":
        result = service.reserve("seat", 3, "lost")
    elif op == "commit":
        result = service.commit(rid, "lost")
    else:
        result = service.cancel(rid, "lost")
    assert isinstance(result, Reservation)
    return result


def crash(root: Path, before: bool, op: str, rid: str) -> None:
    store = open_store(root)

    def interrupt(conn: Connection) -> None:
        os._exit(71)

    if before:
        event.listen(store.engine, "commit", interrupt)
    attempt(store, op, rid)
    os._exit(72)


@pytest.mark.parametrize("before", [True, False])
@pytest.mark.parametrize("op", ["reserve", "commit", "cancel"])
def test_process_crash(tmp_path: Path, before: bool, op: str) -> None:
    with closing(open_store(tmp_path, True)) as initial:
        rid = (
            "" if op == "reserve" else opened(Reservations(initial).reserve("seat", 3, "seed"))
        )
        prior = counts(initial)
        balance = initial.balance()
    process = multiprocessing.get_context("spawn").Process(
        target=crash, args=(tmp_path, before, op, rid)
    )
    process.start()
    process.join(30)
    if process.is_alive():
        process.kill()
        process.join()
        pytest.fail("worker timeout")
    assert process.exitcode == (71 if before else 72)
    with closing(open_store(tmp_path)) as db:
        expected = (prior[0] + 1, 1, prior[2] + 1)
        assert counts(db) == (prior if before else expected)
        if before:
            assert db.balance() == balance
        result = attempt(db, op, rid)
        assert attempt(db, op, rid) == result
        assert counts(db) == expected
        final = db.balance()
        assert final.total == 4 and final.available == (4 if op == "cancel" else 1)
        assert final.consumed == (3 if op == "commit" else 0)


@pytest.mark.parametrize("altered", [True, False])
def test_upgrade_001(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, altered: bool) -> None:
    migrate = sqlite.migrate
    with monkeypatch.context() as patch:
        patch.setattr(sqlite, "migrate", lambda conn: migrate(conn, "001"))
        with closing(open_store(tmp_path, True)) as db:
            with pytest.raises(OperationalError, match="no such table: local_events"):
                counts(db)
            if altered:
                with db.engine.begin() as conn:
                    conn.execute(text("UPDATE balance SET available=3,reserved=1"))
    if altered:
        with pytest.raises(BindingError, match="non-genesis"):
            open_store(tmp_path)
        return
    with closing(open_store(tmp_path)) as db:
        assert db.balance().available == 4 and counts(db) == (0, 0, 0)


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_http(store: SQLiteStore, anyio_backend: str) -> None:
    token = secrets.token_urlsafe()
    auth = {"Authorization": f"Bearer {token}"}
    path = "/v1/reservations"
    command = dict(resource_id="seat", amount=1, idempotency_key="a")
    service = Reservations(store)

    def connect(secret: str | None) -> AsyncClient:
        app = create_app(store.identity, store, service, secret)
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://node")

    async with connect(None) as client:
        assert (await client.post(path, json=command, headers=auth)).status_code == 403
    async with connect(token) as client:
        assert (await client.post(path, json=command)).status_code == 401
        for invalid in [True, 0, -1, 2**63, "1", 1.5]:
            bad = await client.post(path, json={**command, "amount": invalid}, headers=auth)
            assert bad.status_code == 422
        assert counts(store) == (0, 0, 0)
        client.headers.update(auth)
        response = await client.post(path, json=command)
        assert response.status_code == 200
        rid = response.json()["reservation_id"]
        assert (await client.post(path, json={**command, "amount": 2})).status_code == 409
        committed = await client.post(f"{path}/{rid}/commit", json={"idempotency_key": "b"})
        assert committed.json()["state"] == "committed"
        assert (await client.post(path, json=command)).json() == response.json()
        conflict = await client.post(f"{path}/{rid}/cancel", json={"idempotency_key": "c"})
        assert conflict.status_code == 409
        missing = await client.post(f"{path}/missing/cancel", json={"idempotency_key": "d"})
        assert missing.status_code == 404
        with store.engine.begin() as conn:
            conn.exec_driver_sql("""CREATE TRIGGER fail_result BEFORE INSERT ON command_results
                BEGIN SELECT RAISE(ABORT,'injected failure'); END""")
        retry = {**command, "idempotency_key": "retry"}
        assert (await client.post(path, json=retry)).status_code == 503
        assert store.balance().available == 3 and counts(store) == (2, 1, 4)
        with store.engine.begin() as conn:
            conn.exec_driver_sql("DROP TRIGGER fail_result")
        assert (await client.post(path, json=retry)).status_code == 200
        assert counts(store) == (3, 2, 5)


@settings(max_examples=20, deadline=None)
@given(
    st.lists(
        st.tuples(st.sampled_from(["reserve", "commit", "cancel"]), st.integers(-1, 6)),
        min_size=1,
        max_size=18,
    )
)
def test_generated_histories(steps: list[tuple[str, int]]) -> None:
    with TemporaryDirectory() as directory, closing(open_store(Path(directory), True)) as db:
        service = Reservations(db)
        active: dict[str, int] = {}
        consumed = 0
        for i, (op, x) in enumerate(steps):
            key = str(i)
            if op == "reserve":
                if x <= 0:
                    with pytest.raises(ValidationError):
                        service.reserve("seat", x, key)
                else:
                    result = service.reserve("seat", x, key)
                    if x <= 4 - sum(active.values()) - consumed:
                        active[opened(result)] = x
                    else:
                        assert result == Rejection(error="insufficient_rights")
            else:
                rid = next(iter(active), "missing")
                result = (
                    service.commit(rid, key) if op == "commit" else service.cancel(rid, key)
                )
                if rid in active:
                    amount = active.pop(rid)
                    assert isinstance(result, Reservation)
                    if op == "commit":
                        consumed += amount
                else:
                    assert result == Rejection(error="unknown_reservation")
            balance = db.balance()
            assert balance.total == 4 and balance.reserved == sum(active.values())
            assert balance.consumed == consumed
