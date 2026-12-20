# PARADOX architecture

Partition-Aware Resource Allocation and Decentralized Operations eXperiment

## Decisions and boundaries

- Each trusted runtime owns one identity, one API process and one durable SQLite file. Static escrow lets a partition spend only its prior grant. No shared write path exists. A hot node may reject while another has unused rights.
- FastAPI and the CLI will adapt commands to Python services. Inject a transaction factory, clock and peer transport. SQLAlchemy transactions and Alembic migrations belong to persistence. SQLite writers acquire BEGIN IMMEDIATE before reading mutable state. Never hold the writer lock across a network call.
- The ledger, lifecycle records, origin head, signed journal and deduplication results share a local transaction. The transfer record doubles as a retry outbox. After a crash reopen the same database and key. Never bootstrap over missing or rolled-back durable state.
- Replication materializes a separate read model. Anti-entropy and certificates both traverse the injected transport. HTTPX connects processes and a seeded queue connects simulated nodes. Virtual time and deterministic identities make traces replayable. Neither delivery order nor wall time establishes causality.
- Policies propose transfers. The controller schedules faults and reads observations. Neither can debit a ledger. The React client will display observation coverage and age. Global verification requires a complete consistent cut.
- One genesis resource per manifest. Static membership and epochs avoid unsafe reconfiguration. Store the immutable manifest digest locally and check it before reopening. Unallocated capacity stays locked.

## Phase 8 experiment isolation

The benchmark runner freezes an offered demand and fault trace before invoking any policy. Deterministic, time-indexed link changes avoid coupling the fault schedule to policy traffic volume. B0 models a coordinator and B1 deliberately over-allocates disconnected copies. Both controls are confined to the benchmark package. B2–B5 use independent production node services through the simulator. Only the experiment observer can compare all node histories at a single virtual instant.

Each run writes into a new experiment directory. Preserve trace and source digests, software versions, virtual measurements and final SQLite footprint. Missing measurements remain explicit. No benchmark path starts a live node or uses production credentials.

## Phase 7 allocation boundary

Static policies produce integer grant maps before genesis. Adaptive policies consume immutable observations and return proposed transfers. They have no database, transport or clock access. Each simulator donor receives demand samples through scheduled messages. It can read its own signed history to account for prior exports. The experiment observer has no role in policy decisions.

For a rebalance action, enqueue each proposal as a distinct normal prepare command with a deterministic key. The authoritative writer performs validation and idempotency checks again. The usual delivery round sends certificates. This preserves the observer check after each individual debit. Stale decisions can reduce efficiency but cannot bypass escrow.

## Phase 6 network boundary

Each replica pulls from configured neighbors. A signed summary advertises the highest applied contiguous sequence per origin. Request bounded missing ranges and admit signed event strings only through the journal. A buffered suffix never advances a cursor. Cursors are derived from durable validated history, so a restart needs no second progress database.

Real workers poll using the injected HTTP transport. Simulated workers use explicit virtual rounds. Both use the same message handlers, local command services and SQLite transactions. Simulated requests, responses, certificates and receipts cross the same scheduled network boundary. An independent test observer reads authoritative rows after each step. No command consults this observer.

## Phase 5 journal and reconstruction

The signed local journal remains authoritative for this node. Remote history is separate. Validate canonical bytes and origin signatures before buffering. Store incomplete events in SQLite and promote only after validating their predecessors, explicit causes and lifecycle effects. Keep conflicting submissions in a separate audit table. Never replace an accepted event with a later variant.

Reconstruct a projection from genesis on demand in a single SQLite read snapshot. Use a priority queue ordered by origin, epoch and sequence among causally ready events. Compare the local slice with the node's actual balance, lifecycle and transfer records. A projection is a historical cut. It cannot establish global freshness or authorize a local debit. Phase 6 will supply peer synchronization.

## Phase 4 transfer boundaries

Preparation commits a debit and an immutable certificate. Its transfer ID is its opening event ID. A pending export is the durable retry queue. The HTTP worker uses a configured loopback peer map through an injected transport outside the writer transaction. A destination validates a signed proof, then atomically records one import, its credit and a signed acceptance. The sender validates the receipt before recording acknowledgement. No timeout changes a balance.

Until anti-entropy exists, each envelope carries the signed causal ancestors of its final event in dependency order. Store verified remote evidence separately from the local journal. Evidence never mutates balances. This favors self-contained verification over bandwidth efficiency. The only resource effect of a received envelope is first acceptance of its final, locally addressed preparation.

## Phase 3 reservation transaction

One writer context covers validation, request deduplication and all effects. SQLite serializes competing writers before they read. The last immutable local event doubles as the durable sequence and hash head. The opening event ID identifies the reservation. Terminal events depend on the opening event and previous local event. Deterministic IDs avoid a dependency on wall time.

Upgrade revision 001 under the startup writer lock after validating identity. Only untouched Phase 2 grants can migrate. There is no reliable way to infer a signed history for pre-existing changes. HTTP writes require an operator-configured bearer token.

## Phase 10 recovery and observation

The [Docker experiment](deployment.md#docker-crash-experiment) uses the node factory and injects an HTTP transport with a read-only fault profile. The host harness can request actions and observe responses. It has no ledger role. The existing loopback CLI retains its interface and binding.

The simulator increments per-node observation revisions after actions on online nodes and potential database changes from certificates, receipts and batches. The serialized controller reuses a node's projection only while its revision is unchanged. Offline cuts remain stale. The oracle continues checking every transition independently. This cache assumes the simulator is the exclusive writer. It cannot be reused for independently writing processes.

The debugger records the position of externally scheduled actions relative to executed queue entries. Internal messages and adaptive actions are regenerated. A separate simulator compares per-step hashes of the visible frame, authoritative cut and new trace records. This tests reproducibility of the observed execution within the same session. It does not attest every internal byte or prove protocol safety. The interactive prefix bound limits replay work. The spending protocol and formal invariants are unchanged.

## Phase 9 control center

The React application consumes a [loopback experiment service](../controller/README.md) over same-origin HTTP and WebSockets. The service serializes controls, playback and observation on one event loop. It runs independent benchmarks in a worker thread. The five SQLite stores remain the only spending authorities. Browser state and simulator observations have no direct write path to a ledger. No protocol transition or mathematical invariant changes.

The simulator can sample all live stores between events despite a partition. A stopped store or lost observation stream prevents a fresh verification claim. The UI marks replica lag separately and animates trace deliveries only. Controls act on simulated nodes. Native multi-process labs have separate API endpoints.

## Phase 2 startup

Provisioning and serving are separate commands. An operator supplies a trusted manifest and a private key for exactly one registered node. Check the derived Ed25519 public key before opening storage. A fresh node directory is the creation boundary. Only explicit initialization may create it. An existing directory must have a complete database even during repeated initialization. A failed first installation may therefore require operator investigation.

Run the first Alembic migration and insert the single local grant in one SQLite writer transaction. Bind the canonical manifest bytes and SHA-256 digest to the identity and epoch. Reopening validates schema and binding without rewriting balances. Local read requests use an injected store. There is no peer traffic or time-dependent operation yet.

See [roadmap](roadmap.md) for delivery order. [Status](../IMPLEMENTATION_STATUS.md) records what runs today.
