"""One database per node with explicit, exclusive first installation."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.pool import QueuePool

from backend.domain import Balance
from backend.runtime.identity import BindingError, Identity, canonical


def migrate(conn: Connection, revision: str = "head") -> None:
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).with_name("migrations")).replace("%", "%%")
    )
    config.attributes["connection"] = conn
    command.upgrade(config, revision)


def install(conn: Connection, identity: Identity) -> None:
    migrate(conn)
    conn.execute(
        text(
            "INSERT INTO identity(singleton,node_id,epoch,manifest,digest) "
            "VALUES(1,:node,1,:manifest,:digest)"
        ),
        dict(
            node=identity.grant.node_id,
            manifest=canonical(identity.genesis),
            digest=identity.digest,
        ),
    )
    conn.execute(
        text("INSERT INTO balance(singleton,available,reserved,consumed) VALUES(1,:grant,0,0)"),
        {"grant": identity.grant.amount},
    )


class SQLiteStore:
    def __init__(self, engine: Engine, identity: Identity):
        self.engine = engine
        self.identity = identity

    @classmethod
    def open(cls, home: Path, identity: Identity, *, initialize: bool = False) -> "SQLiteStore":
        path = (home / "node.sqlite3").resolve()
        if initialize:
            try:
                home.mkdir(mode=0o700)
            except FileExistsError:
                pass
            else:
                path.touch(mode=0o600, exist_ok=False)
                return cls._connect(path, identity, True)
        if not path.is_file():
            raise BindingError("missing database, refusing to recreate rights")
        return cls._connect(path, identity, False)

    @classmethod
    def _connect(cls, path: Path, identity: Identity, fresh: bool) -> "SQLiteStore":
        def connect() -> sqlite3.Connection:
            db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, check_same_thread=False)
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            return db

        engine = create_engine("sqlite://", creator=connect, poolclass=QueuePool)
        store = cls(engine, identity)
        try:
            with engine.begin() as conn:
                conn.exec_driver_sql("BEGIN IMMEDIATE")
                if fresh:
                    install(conn, identity)
                revision = conn.scalar(text("SELECT version_num FROM alembic_version"))
                balance = store._read(conn)
                if revision == "001":
                    if (
                        balance.available != identity.grant.amount
                        or balance.reserved
                        or balance.consumed
                    ):
                        raise BindingError("cannot migrate non-genesis balances")
                    migrate(conn)
                elif revision in ("002", "003"):
                    migrate(conn)
                elif revision != "004":
                    raise BindingError("unsupported database revision")
        except BaseException:
            engine.dispose()
            raise
        return store

    def _read(self, conn: Connection) -> Balance:
        row = (
            conn.execute(
                text(
                    "SELECT node_id,epoch,manifest,digest,available,reserved,consumed "
                    "FROM identity JOIN balance USING(singleton) WHERE singleton=1"
                )
            )
            .mappings()
            .one_or_none()
        )
        if (
            row is None
            or row["node_id"] != self.identity.grant.node_id
            or row["epoch"] != 1
            or row["digest"] != self.identity.digest
            or row["manifest"] != canonical(self.identity.genesis)
        ):
            raise BindingError("incomplete or conflicting genesis binding")
        return Balance(
            node_id=row["node_id"],
            available=row["available"],
            reserved=row["reserved"],
            consumed=row["consumed"],
        )

    @contextmanager
    def writer(self) -> Iterator[tuple[Connection, Balance]]:
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            yield conn, self._read(conn)

    def balance(self) -> Balance:
        with self.engine.connect() as conn:
            return self._read(conn)

    @contextmanager
    def snapshot(self) -> Iterator[tuple[Connection, Balance]]:
        with self.engine.connect() as conn:
            conn.exec_driver_sql("BEGIN")
            yield conn, self._read(conn)

    def close(self) -> None:
        self.engine.dispose()
