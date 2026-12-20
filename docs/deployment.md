# Local execution

Use PowerShell from the repository root. This demonstration creates one trusted manifest for twelve seats and three randomly generated Ed25519 keys under your local application data directory. Each node receives four seats. Keep this directory private. The raw 32-byte key files are unencrypted. For independent hosts, distribute only the intended private key to each node and verify the manifest through a trusted channel.

## First installation

```powershell
uv sync --locked --python 3.13
$lab = Join-Path $env:LOCALAPPDATA "PARADOX-lab"
uv run --locked python -m backend.cli demo $lab
if ($LASTEXITCODE) { throw "Demo directory must be new" }
foreach ($n in "A","B","C") {
    uv run --locked python -m backend.cli init --manifest "$lab/genesis.json" --node $n --key "$lab/$n.key" --home "$lab/$n"
    if ($LASTEXITCODE) { throw "Initialization failed for $n" }
}
```

Only demo creates keys. Repeat the foreach block with the same arguments to validate existing bindings. A changed manifest, wrong key or incomplete state fails startup. Never use init to replace a lost home. If the whole directory disappears, the operator must prevent accidental reprovisioning. A new path is indistinguishable from a first installation. Storage cloning and rollback are outside scope.

## Start or restart

Stop older processes first. Revision 001 homes automatically migrate to 004 with the matching identity and untouched initial grant. Revisions 002 and 003 retain their existing reservation histories, retry results, transfers and balances. The new schema adds durable dependency buffering and quarantine. Downgrading would lose durable state and is disabled.

The server enables write routes only when PARADOX_WRITE_TOKEN is nonempty at startup. For an isolated local lab, generate a high-entropy secret in the parent PowerShell session. Launch the node and client terminals from that session so they inherit it, or provision the same secret separately through a local secret manager. Never commit the value or include it in a URL.

```powershell
$env:PARADOX_WRITE_TOKEN = uv run --locked python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Anyone with this token can operate on any reservation and prepare transfers on that node. Use separate secrets for separate trust domains. Peer messages use signatures and never carry the operator token. For read-only use, leave the variable unset. This also disables acceptance and background retries.

Run this block in three terminals, choosing a different node in each. Each terminal owns its server. Stop it with Ctrl+C.

```powershell
$lab = Join-Path $env:LOCALAPPDATA "PARADOX-lab"
$n = Read-Host "Node (A, B or C)"
$ports = @{A=8101; B=8102; C=8103}
$port = $ports[$n]
$routes = @()
foreach ($peer in "A","B","C") {
    if ($peer -ne $n) { $routes += @("--peer", "$peer=$($ports[$peer])") }
}
uv run --locked python -m backend.cli serve --manifest "$lab/genesis.json" --node $n --key "$lab/$n.key" --home "$lab/$n" --port $port @routes
```

From a fourth terminal, read each authority independently.

```powershell
foreach ($port in 8101,8102,8103) {
    Invoke-RestMethod "http://127.0.0.1:$port/v1/node" | ConvertTo-Json
}
```

Expect different node IDs and a common genesis digest. Files A/node.sqlite3, B/node.sqlite3 and C/node.sqlite3 each contain one authority. Serve never initializes storage. The automated equivalent uses temporary directories and dynamic ports.

```powershell
uv run --locked pytest -q tests/test_nodes.py tests/test_transfers.py tests/test_simulator.py
```

## Delivery and recovery

With writes enabled the node also pulls signed journal ranges from each configured peer. A pull sweep is followed by a two-second wait. Configure both directions to exchange observations both ways. A chain of bidirectional routes supports indirect synchronization. Transfers require a direct sender route to the destination. Peers never forward a spendable credit on the basis of synchronization alone.

Each --peer NODE=PORT entry configures an outbound loopback route. Omitting an entry simulates an unavailable route for that sender. A registered destination can still receive a prepared grant later. Restart the sender with the missing route to resume delivery. Keep both endpoints writable. No controller, database copying or reinitialization is required.

The worker scans unacknowledged exports at startup and waits one second between scans. Each HTTP exchange has a three-second inactivity timeout and a ten-second overall deadline. A failed attempt logs transfer_pending with the ID and error type. A missing route, an unavailable destination or a bad receipt leaves the original debit in place. Check the peer identity, ports, manifest and write enablement. Never refund or delete a pending export manually.

## Simulated control center

See the [interactive replay workflow](../frontend/README.md#replay-debugger) for simulation debugging.

Use the [local setup](../README.md#local-control-center) to run an isolated experiment on loopback. It does not attach to the node processes above. Keep port 8765 private and stop the controller with Ctrl+C. Playwright starts its own disposable experiment on port 8876.

## Docker crash experiment

On POSIX hosts, the disposable harness keeps the project and key directories owner-only. It grants group read on each temporary key and supplies its numeric group to the containers. Each service receives just its own key as a read-only file mount. This lets the capability-free processes read their key on Linux. Standalone CLI keys remain owner-only.

Use the [root commands](../README.md#phase-10-crash-and-recovery) with a local Linux Docker engine and Compose. The generated lab directory must be accessible to the daemon. Each run provisions a new random project, three Ed25519 identities and a temporary operator token. The digest-pinned image installs the locked production environment. Only backend and integration source, package metadata and the lockfile enter the build. Never add live keys to the image.

Each service runs one Uvicorn process on port 8080, exposed only on a dynamically assigned loopback port. The harness discovers ports again after restart. The containers share the read-only public manifest, lab token and phase file. Each sees only its own private key and SQLite volume. The harness switches peer traffic between isolation, certificate hold with synchronization enabled, duplicate delivery with lost receipts and normal delivery. These are application transport faults. Both SIGKILL exits are real. No Docker socket is mounted in a service.

The harness checks the fifth denial at A, the sender denial at B, equal receipts on duplicate acceptance, pending sender state, both exit codes, the retried identity and complete agreement of replay projections. It checks conservation at quiescent resource checkpoints, counting prepares at their source and imports at their destination. Sequential HTTP reads do not establish a consistent cut under concurrent spending. During the crash interval the global state is unknown.

Inspect data/paradox*/result.json after success. The harness calls Compose down with volumes for its own randomly named project and removes its generated secrets after teardown. Interrupting the harness or losing Docker may leave disposable resources behind. Verify the exact project and private path before manually cleaning up. Avoid publishing any lab directory.
