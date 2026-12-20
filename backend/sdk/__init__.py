"""Async operator client for one local PARADOX authority."""

from types import TracebackType
from typing import Self

import httpx
from pydantic import TypeAdapter

from backend.api.node import Snapshot
from backend.domain import Identifier, Preparation, Reservation
from backend.journal.service import Report
from backend.reservations.service import Key, Reserve
from backend.transfers.service import Prepare, Status


class NodeError(Exception):
    """A node returned an unsuccessful HTTP status."""

    def __init__(self, status: int, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(f"HTTP {status} {detail}")


class NodeClient:
    """One loopback endpoint. Callers retain their own retry keys."""

    def __init__(
        self,
        port: int,
        token: str | None = None,
        *,
        timeout: float = 5,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("invalid node port")
        self._http = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            timeout=timeout,
            transport=transport,
            follow_redirects=False,
        )
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}

    async def __aenter__(self) -> Self:
        await self._http.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self._http.aclose()

    async def _request(self, path: str, body: dict[str, object] | None = None) -> bytes:
        response = await self._http.request(
            "GET" if body is None else "POST",
            path,
            json=body,
            headers={} if path == "/v1/node" else self._headers,
        )
        if not response.is_success:
            try:
                detail = response.json()["detail"]
            except (ValueError, KeyError, TypeError):
                detail = None
            raise NodeError(
                response.status_code,
                detail if isinstance(detail, str) else response.reason_phrase,
            )
        return response.content

    async def snapshot(self) -> Snapshot:
        return Snapshot.model_validate_json(await self._request("/v1/node"))

    async def reserve(self, resource_id: str, amount: int, idempotency_key: str) -> Reservation:
        body = Reserve(resource_id=resource_id, amount=amount, idempotency_key=idempotency_key)
        return Reservation.model_validate_json(
            await self._request("/v1/reservations", body.model_dump())
        )

    async def _finish(self, rid: str, op: str, key: str) -> Reservation:
        identifier = TypeAdapter(Identifier).validate_python(rid, strict=True)
        body = Key(idempotency_key=key)
        return Reservation.model_validate_json(
            await self._request(f"/v1/reservations/{identifier}/{op}", body.model_dump())
        )

    async def commit(self, reservation_id: str, idempotency_key: str) -> Reservation:
        return await self._finish(reservation_id, "commit", idempotency_key)

    async def cancel(self, reservation_id: str, idempotency_key: str) -> Reservation:
        return await self._finish(reservation_id, "cancel", idempotency_key)

    async def prepare(
        self, resource_id: str, destination: str, amount: int, idempotency_key: str
    ) -> Preparation:
        body = Prepare(
            resource_id=resource_id,
            destination=destination,
            amount=amount,
            idempotency_key=idempotency_key,
        )
        return Preparation.model_validate_json(
            await self._request("/v1/transfers", body.model_dump())
        )

    async def transfer_status(self, transfer_id: str) -> Status:
        identifier = TypeAdapter(Identifier).validate_python(transfer_id, strict=True)
        return Status.model_validate_json(await self._request(f"/v1/transfers/{identifier}"))

    async def replay(self) -> Report:
        return Report.model_validate_json(await self._request("/v1/journal/replay"))

    async def events(self) -> list[str]:
        return TypeAdapter(list[str]).validate_json(await self._request("/v1/journal/events"))
