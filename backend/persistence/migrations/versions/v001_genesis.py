"""One immutable binding and local escrow row per database."""

import sqlalchemy as sa
from alembic import op

revision = "001"
down_revision = None


def upgrade() -> None:
    op.create_table(
        "identity",
        sa.Column("singleton", sa.Integer, primary_key=True),
        sa.Column("node_id", sa.Text, nullable=False),
        sa.Column("epoch", sa.Integer, nullable=False),
        sa.Column("manifest", sa.Text, nullable=False),
        sa.Column("digest", sa.Text, nullable=False),
        sa.CheckConstraint("singleton = 1 AND epoch = 1"),
    )
    op.create_table(
        "balance",
        sa.Column(
            "singleton", sa.Integer, sa.ForeignKey("identity.singleton"), primary_key=True
        ),
        sa.Column("available", sa.Integer, nullable=False),
        sa.Column("reserved", sa.Integer, nullable=False),
        sa.Column("consumed", sa.Integer, nullable=False),
        sa.CheckConstraint("singleton = 1"),
        *(
            sa.CheckConstraint(f"typeof({name}) = 'integer' AND {name} >= 0")
            for name in ("available", "reserved", "consumed")
        ),
    )
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER immutable_{action} BEFORE {action} ON identity
                       BEGIN SELECT RAISE(ABORT, 'immutable genesis'); END""")


def downgrade() -> None:
    raise RuntimeError("cannot discard an authoritative identity or ledger")
