"""Separate pending causal history from immutable conflict audit records."""

from alembic import op

revision = "004"
down_revision = "003"


def upgrade() -> None:
    op.execute("""CREATE TABLE buffered_events(
        event_id TEXT PRIMARY KEY NOT NULL,
        origin TEXT NOT NULL,
        sequence INTEGER NOT NULL CHECK(sequence>0),
        body TEXT NOT NULL,
        UNIQUE(origin,sequence)
    )""")
    op.execute("""CREATE TABLE quarantine(
        fingerprint TEXT PRIMARY KEY NOT NULL,
        event_id TEXT,
        reason TEXT NOT NULL,
        body TEXT NOT NULL
    )""")
    for operation in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER protect_quarantine_{operation}
            BEFORE {operation} ON quarantine
            BEGIN SELECT RAISE(ABORT,'immutable quarantine'); END""")


def downgrade() -> None:
    raise RuntimeError("cannot discard pending events or quarantine")
