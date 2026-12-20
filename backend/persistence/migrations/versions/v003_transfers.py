"""Immutable transfer records, receipts and verified remote evidence."""

from alembic import op

revision = "003"
down_revision = "002"


def upgrade() -> None:
    op.execute("""CREATE TABLE evidence(
        event_id TEXT PRIMARY KEY NOT NULL,
        origin TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK(sequence>0),
        body TEXT NOT NULL,
        UNIQUE(origin, sequence)
    )""")
    op.execute("""CREATE TABLE exports(
        transfer_id TEXT PRIMARY KEY NOT NULL REFERENCES local_events(event_id),
        destination TEXT NOT NULL,
        amount INTEGER NOT NULL CHECK(typeof(amount)='integer' AND amount>0)
    )""")
    op.execute("""CREATE TABLE imports(
        transfer_id TEXT PRIMARY KEY NOT NULL REFERENCES evidence(event_id),
        receipt_id TEXT NOT NULL UNIQUE REFERENCES local_events(event_id)
    )""")
    op.execute("""CREATE TABLE acknowledgements(
        transfer_id TEXT PRIMARY KEY NOT NULL REFERENCES exports(transfer_id),
        receipt_id TEXT NOT NULL UNIQUE REFERENCES evidence(event_id),
        event_id TEXT NOT NULL UNIQUE REFERENCES local_events(event_id)
    )""")
    for table in ("evidence", "exports", "imports", "acknowledgements"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER protect_{table}_{operation}
               BEFORE {operation} ON {table}
               BEGIN SELECT RAISE(ABORT,'immutable transfer record'); END""")


def downgrade() -> None:
    raise RuntimeError("cannot discard unresolved or accepted transfers")
