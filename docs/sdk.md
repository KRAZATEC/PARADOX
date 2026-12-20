# Python SDK

The MIT-licensed `paradox-escrow` wheel contains the typed async client and node runtime, including SQLite migrations. The source distribution also includes the controller, simulator, tests and research tools. Python 3.11 or later is required. Install into a dedicated environment because the package uses the top-level name `backend`.

## Try the API

From a source checkout, run `uv sync --locked --python 3.13`. Start the [local node lab](deployment.md) and use the same operator token in the client shell. Save the following as example.py and run `uv run --locked python example.py`. This example reserves and then releases a seat on A. It leaves two signed events. Repeating it with the same IDs returns the original results.

```python
import asyncio
import os

from backend.sdk import NodeClient, NodeError


async def main() -> None:
    async with NodeClient(8101, os.environ["PARADOX_WRITE_TOKEN"]) as node:
        before = await node.snapshot()
        if before.balance.node_id != "A" or before.resource_id != "seat":
            raise RuntimeError("Unexpected node or resource")
        try:
            hold = await node.reserve("seat", 1, "example_hold_1")
            released = await node.cancel(hold.reservation_id, "example_release_1")
        except NodeError as exc:
            print(exc.status, exc.detail)
            raise
        print(released.state, (await node.snapshot()).balance)


asyncio.run(main())
```

## Client contract

Use `async with NodeClient(port, token=None, timeout=5)` for one authority. HTTPX connects to 127.0.0.1 without environment proxies or redirect following. The timeout is in seconds per HTTPX operation. Pass an async transport only for trusted test fixtures. Keep tokens out of source code, URLs and logs. The simulator controller has a separate API.

| Awaitable | Result | Semantics |
|---|---|---|
| snapshot() | Snapshot | Public local balance, resource, epoch and manifest digest |
| reserve(resource_id, amount, idempotency_key) | Reservation | Positive integer amount, open hold |
| commit(reservation_id, idempotency_key) | Reservation | Permanently consume the hold |
| cancel(reservation_id, idempotency_key) | Reservation | Release the hold |
| prepare(resource_id, destination, amount, idempotency_key) | Preparation | Debit the sender and enqueue delivery |
| transfer_status(transfer_id) | Status | Query the sender for pending_ack or acknowledged |
| events() | list[str] | Canonical signed JSON from the applied journal |
| replay() | Report | Projection, missing dependencies, quarantine count and local discrepancies |

Only snapshot is public. A successful prepare is a durable debit. If B is serving with A configured as its peer, sending one right is `prepared = await b.prepare("seat", "A", 1, "shipment_1")`. Recheck `await b.transfer_status(prepared.transfer_id)` on B. The node retries delivery itself. A missing receipt may follow a successful credit. Never refund or submit a replacement transfer because a deadline expired.

Generate and durably retain a distinct key for each logical write, including each lifecycle action. Keys are shared across operations at a node and use 1–96 ASCII letters, digits, underscores or hyphens. After an HTTPX transport failure, the effect is unknown. Retry the identical call at the same node with the same key. A replayed reservation response can describe an earlier state. Use replay for current history. A local projection cannot certify global conservation.

Pydantic ValidationError covers invalid inputs and response schema mismatches. NodeError exposes status and detail for HTTP errors. Handle 409 by checking the reason, including insufficient_rights, already_final or key_conflict. Do not automatically change the key. See the [HTTP reference](api_reference.md) for authentication, HTTP 404 and server failures.

## Verify an installed wheel

In a disposable source checkout with the [local artifacts](release.md) built, run the following PowerShell commands. The isolated interpreter ignores the checkout on its import path. The smoke test provisions temporary keys and storage, launches a real node and checks all eight methods. A pending transfer remains in this disposable test because there is no second server.

```powershell
$env:UV_PROJECT_ENVIRONMENT = ".tools/wheel-check"
uv sync --locked --no-install-project --python 3.13
uv pip install --python .tools/wheel-check/Scripts/python.exe --no-deps release/paradox_escrow-1.0.0rc1-py3-none-any.whl
.tools/wheel-check/Scripts/python.exe -I scripts/wheel_smoke.py
Remove-Item Env:UV_PROJECT_ENVIRONMENT
```
