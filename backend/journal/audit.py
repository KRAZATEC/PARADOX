"""Audit data is never a source of spendable rights."""

import hashlib

from sqlalchemy import Connection, text

from backend.journal.validation import InvalidProof


class Conflict(InvalidProof):
    def __init__(self, eid: str, raw: str):
        super().__init__("conflicting event identity")
        self.eid = eid
        self.raw = raw


def quarantine(conn: Connection, eid: str | None, raw: str, reason: str) -> None:
    fingerprint = hashlib.sha256(raw.encode()).hexdigest()
    conn.execute(
        text(
            "INSERT INTO quarantine(fingerprint,event_id,body,reason) "
            "VALUES(:fp,:id,:raw,:reason) "
            "ON CONFLICT(fingerprint) DO NOTHING"
        ),
        dict(fp=fingerprint, id=eid, raw=raw, reason=reason),
    )
