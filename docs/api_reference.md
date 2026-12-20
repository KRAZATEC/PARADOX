# API reference

For typed local node operations see the [Python SDK](sdk.md).

## Local HTTP

Each process listens only on 127.0.0.1. The read endpoints require no token and are visible to local users. Keep these ports private.

| Route | Response |
|---|---|
| GET /health | status equal to ready and node_id after reading the local database |
| GET /v1/node | cluster_id, resource_id, genesis_sha256, origin_epoch and balance with node_id, available, reserved and consumed |
| GET /docs | Interactive OpenAPI documentation |

An unavailable or mismatched local read returns HTTP 503. A successful response covers only the local authority. It cannot establish a global invariant.

## Peer synchronization

POST /peer/sync is an internal loopback endpoint. A configured write token enables it. Requests authenticate with registered Ed25519 identities and do not carry operator credentials. A signed probe returns a signed summary. A signed fetch names one origin and its first missing sequence and returns up to 64 consecutive events. The receiver validates every event through journal intake. Disabled exchange returns 403, invalid signed requests return 400 and malformed input returns 422.

## Journal

All journal routes require the node's bearer token. They are disabled when PARADOX_WRITE_TOKEN is unset. The node accepts signed observations for research and inspection. Only the reservation and transfer protocols can change spendable balances.

| Route | Input or result |
|---|---|
| GET /v1/journal/events | Array of canonical signed JSON strings in deterministic replay order. Excludes buffered and quarantined records. |
| POST /v1/journal/ingest | Supply an array in that format, in any order. Returns a replay report. An empty array rechecks the buffer. |
| GET /v1/journal/replay | Rebuild from genesis in one read snapshot and compare with local state. |
| GET /v1/journal/quarantine | Array of audit entries containing the raw submission, SHA-256 fingerprint, reason and event ID when known. |

Inspect a running node with the same token used at startup.

```powershell
$headers = @{Authorization = "Bearer $env:PARADOX_WRITE_TOKEN"}
$url = "http://127.0.0.1:8101/v1/journal"
$report = Invoke-RestMethod -Uri "$url/replay" -Headers $headers
$report | ConvertTo-Json -Depth 10
```

The projection covers only known history. It includes balances, reservation states, transfer records, in_transit, per-node sequences and the replay order. A zero sequence can mean a peer has never been observed. The global_status remains UNKNOWN/STALE. A matching local record does not certify the cluster.

The waiting map lists unresolved direct causes by event ID. The quarantined count is cumulative across submissions. HTTP 200 means the batch was processed. Check these fields for excluded events. Older trusted records remain intact. The local_mismatches array names any differences in balance, reservations, exports, imports or acknowledgements. Investigate discrepancies before further writes. Replay never repairs the database. Unverifiable stored history returns HTTP 503.

## Rights transfers

Use the sender's bearer token for both client routes. The idempotency namespace is shared with reservations. A request must target a distinct member of the same genesis.

| Route | Behavior |
|---|---|
| POST /v1/transfers | Supply resource_id, destination, amount and idempotency_key. HTTP 202 returns the durable preparation with transfer_id, sender, destination and amount. |
| GET /v1/transfers/{transfer_id} | Sender returns that preparation plus state pending_ack or acknowledged. Unknown exports return 404. |
| POST /peer/accept | Internal transport route. A signed proof for this recipient authorizes the import. Returns the original signed receipt on replay. Invalid proofs return 400 and malformed envelopes 422. |

An unknown resource returns 404. Invalid destinations, insufficient rights and key conflicts return 409. Retry an ambiguous POST with the original body. A 202 response means the sender has debited its balance. Delivery may still be pending. The sender cannot infer whether a missing receipt means no credit or a lost reply. No unilateral cancellation exists.

With [the local lab](deployment.md) running, move one available unit from B to A. Preserve $body when retrying. Repeat the last command to check progress.

```powershell
$url = "http://127.0.0.1:8102/v1/transfers"
$headers = @{Authorization = "Bearer $env:PARADOX_WRITE_TOKEN"}
$body = @{resource_id="seat"; destination="A"; amount=1; idempotency_key=[guid]::NewGuid().ToString()} | ConvertTo-Json
$transfer = Invoke-RestMethod -Method Post -Uri $url -Headers $headers -ContentType application/json -Body $body
Invoke-RestMethod -Uri "$url/$($transfer.transfer_id)" -Headers $headers
```

## Reservations

Enable writes before starting the node as described in [deployment](deployment.md). Send JSON and an Authorization header containing Bearer followed by a space and the configured token.

| POST route | Body fields | Effect |
|---|---|---|
| /v1/reservations | resource_id, amount, idempotency_key | available to reserved |
| /v1/reservations/{reservation_id}/commit | idempotency_key | reserved to consumed |
| /v1/reservations/{reservation_id}/cancel | idempotency_key | reserved to available |

Amounts are strict positive integers up to 2^63−1. Identifiers and keys contain 1–96 ASCII letters, digits, underscores or hyphens. A 200 response includes node_id, resource_id, reservation_id, amount and state (open, committed or cancelled). The original reserve response remains open on retry even after a terminal action.

Use one key per logical command across all routes on a node. If a reply is lost or the server returns a transient error, retry the exact request with the same key. Valid requests that fail a business rule retain that result. A new attempt after rights become available needs a new key.

| HTTP status | Meaning |
|---|---|
| 401 / 403 | Invalid credentials / writes disabled |
| 404 | unknown_resource or unknown_reservation |
| 409 | insufficient_rights, already_final or key_conflict |
| 422 | Invalid request shape, identifier or quantity, no key consumed |
| 503 | Local storage unavailable. Retry the same command and key after recovery |

### PowerShell example

From a client terminal with the same token in its environment, reserve one unit on A and then cancel it. To consume it instead, change cancel to commit before sending the second command. Save the two keys for retries.

```powershell
$url = "http://127.0.0.1:8101/v1/reservations"
$headers = @{Authorization = "Bearer $env:PARADOX_WRITE_TOKEN"}
$body = @{resource_id="seat"; amount=1; idempotency_key=[guid]::NewGuid().ToString()} | ConvertTo-Json
$r = Invoke-RestMethod -Method Post -Uri $url -Headers $headers -ContentType application/json -Body $body
$finish = @{idempotency_key=[guid]::NewGuid().ToString()} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$url/$($r.reservation_id)/cancel" -Headers $headers -ContentType application/json -Body $finish
```

## Local experiment API

POST /api/replay with the same bearer token freezes the current simulation prefix. It returns frames, the first mismatch index or null, and a truncated flag. Only one replay runs at once. A second concurrent request receives HTTP 409.

The [control center](../controller/README.md) serves its own endpoints on port 8765. POST /api/control accepts JSON such as `{"op":"reserve","node":"A","amount":2}` or `{"op":"link","node":"A","peer":"B","link":{"drop":["receipt"]}}`. POST /api/compare accepts `{"seed":17,"capacity":12,"alpha_percent":50}`. Both require the per-launch bearer token. Stream updates arrive over /stream after authentication. A successful control response includes an observation. Check trace results for domain-level rejection.

## Python domain API

Import from backend.domain. Construct Genesis with cluster_id, resource_id, capacity and a tuple of Grant(node_id, public_key, amount) values using keyword arguments. Keys are 32-byte lowercase hex encodings checked for shape and uniqueness only. Validation raises pydantic.ValidationError.

Observation.check(genesis) returns a Verdict. Supply balances and prepared records as tuples and accepted and acknowledged transfer IDs as frozensets. All records belong to the enclosing cluster and resource. Leave complete_fresh_cut false unless an external collector established coverage, causal consistency and freshness. The checker cannot discover omitted transfers on its own. Only interpret in_transit after validating coverage. See tests/test_domain.py for examples.

The [protocol contract](../research/protocol_specification.md) describes transaction ordering and canonical event encoding.
