"""Node-local journal, lifecycle and idempotency."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade() -> None:
    op.execute("""CREATE TABLE local_events (
        origin_sequence INTEGER PRIMARY KEY CHECK(origin_sequence > 0),
        event_id TEXT NOT NULL UNIQUE,
        event_hash TEXT NOT NULL,
        body TEXT NOT NULL
    )""")
    op.execute("""CREATE TABLE reservations (
        reservation_id TEXT PRIMARY KEY NOT NULL REFERENCES local_events(event_id),
        amount INTEGER NOT NULL CHECK(typeof(amount)='integer' AND amount > 0),
        state TEXT NOT NULL CHECK(state IN ('open','committed','cancelled'))
    )""")
    op.execute("""CREATE TABLE command_results (
        request_key TEXT PRIMARY KEY NOT NULL,
        request TEXT NOT NULL,
        result TEXT NOT NULL
    )""")
    for table in ("local_events", "command_results"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER protect_{table}_{operation} BEFORE {operation}
                ON {table} BEGIN SELECT RAISE(ABORT,'immutable record'); END""")
    op.execute("""CREATE TRIGGER guard_transition BEFORE UPDATE ON reservations
        WHEN OLD.state != 'open' OR NEW.state = 'open' OR NEW.amount != OLD.amount
             OR NEW.reservation_id != OLD.reservation_id
        BEGIN SELECT RAISE(ABORT,'invalid lifecycle transition'); END""")
    op.execute("""CREATE TRIGGER retain_reservation BEFORE DELETE ON reservations
        BEGIN SELECT RAISE(ABORT,'durable reservation'); END""")


def downgrade() -> None:
    raise RuntimeError("refusing to discard signed events and reservation state")
