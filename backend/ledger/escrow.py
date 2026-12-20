"""Apply a guarded bucket movement under the current writer lock."""

from sqlalchemy import Connection, text

from backend.domain import Lifecycle


def move(conn: Connection, state: Lifecycle, amount: int) -> None:
    available, reserved, consumed = {
        Lifecycle.OPEN: (-amount, amount, 0),
        Lifecycle.COMMITTED: (0, -amount, amount),
        Lifecycle.CANCELLED: (amount, -amount, 0),
    }[state]
    result = conn.execute(
        text(
            "UPDATE balance SET available=available+:a,reserved=reserved+:r,"
            "consumed=consumed+:c WHERE singleton=1 "
            "AND available>=:need_a AND reserved>=:need_r"
        ),
        dict(
            a=available,
            r=reserved,
            c=consumed,
            need_a=max(0, -available),
            need_r=max(0, -reserved),
        ),
    )
    if result.rowcount != 1:
        raise ValueError("inconsistent escrow debit")
