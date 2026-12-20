# Protocol contract v1

## Bootstrap and transactions

Validate a trusted manifest with cluster_id, resource_id, capacity, nodes (identity and public key) and exact per-node allocation. Pin its canonical digest with the local identity at first initialization. Same binding is a no-op. Reject any difference. Epoch is fixed at 1 for the MVP. Persist the origin sequence across restart. No capacity edit, epoch reset or mint command exists.

For each local command serialize writers, validate input and look up the node-scoped idempotency key inside the transaction. Compare canonical operation and arguments excluding the key. A match returns the stored response before lifecycle checks. Different content conflicts. Persist deterministic business rejections for valid keyed requests. Roll back on internal failure. Commit the changed balances, lifecycle row, signed event, next sequence, head hash and response together before replying.

| Command | Preconditions | Atomic effect |
|---|---|---|
| reserve | local resource, 0 < x ≤ A | A decreases by x, R increases by x, create open ID |
| commit | local open ID | R decreases by its amount, C increases, mark committed |
| cancel | local open ID | R decreases by its amount, A increases, mark cancelled |
| prepare | distinct authorized peer, 0 < x ≤ A | debit A, store unique transfer and signed preparation |
| accept | valid unseen preparation for self | credit A once, persist import and signed receipt |
| acknowledge | matching signed receipt for local preparation | mark received, no balance effect |

## Journal and wire contract

For Phase 3, the event ID is the lowercase SHA-256 hex digest of the canonical JSON array [manifest_digest, node_id, 1, sequence]. The reserve event ID doubles as reservation_id. Event types reserve, commit and cancel all carry amount and reservation_id in payload. The node's local_events table stores canonical signed JSON and uses the sequence as primary key since a database has one immutable origin and epoch. The highest committed sequence defines the local head. Rejected commands have no domain event. The command_results table retains both successes and deterministic rejections without expiry.

Each event has schema_version, event_id, cluster_id, origin_node_id, origin_epoch, origin_sequence, resource_id, event_type, payload, dependencies, previous_hash, event_hash and signature. Sequence starts at 1 with 64 zero hex digits as predecessor. Dependencies are sorted unique event IDs including the prior local event when present and explicit cross-origin causes. Require the opening event for a terminal transition, preparation for acceptance and acceptance for acknowledgement.

Canonical bytes use UTF-8 JSON with ASCII identifiers and field names, sorted keys recursively, no whitespace, integer decimal numbers only, no duplicate keys, no floats or nulls. Strings use Python json.dumps with ensure_ascii=True and separators (comma and colon). Encode binary fields in lowercase hex. Sort node entries by ID. SHA-256 over the canonical event excluding event_hash and signature gives event_hash. Sign the ASCII prefix PARADOX/v1/event/ followed by the raw digest using Ed25519. Audit timestamps and diagnostics are outside domain events.

The preparation event is the certificate. Its payload binds transfer_id, destination and amount. The acceptance event is the receipt and binds the same fields plus preparation hash and sender. Verify registered signer, version, cluster, resource, epoch, endpoints, amount, chain, hash, signature and dependencies before import. Replay of identical accepted content returns the durable receipt. Uniquely index event_id, origin tuple (node, epoch, sequence) and import transfer_id. Quarantine conflicting content for investigation without changing balances.

## Phase 4 transfer encoding

Transfer events use the same deterministic event ID convention as reservations. The signed prepare payload contains transfer_id equal to event_id, amount and destination. The signed accept payload copies those fields and adds sender and preparation_hash. The sender appends acknowledge with the accept payload plus receipt_id. Each event depends on its previous local event when present. Accept also requires prepare and acknowledge requires accept. All dependency lists are sorted and deduplicated.

The JSON envelope contains an events array of canonical signed event strings. Ancestors precede dependents, with a single final root of type prepare or accept. Verify each event's exact encoding, schema, epoch, ID, genesis scope, registered signature, predecessor hash and direct causes. Reject missing, duplicate, unrelated and conflicting events. Local-origin evidence must match the local journal byte for byte. A receiver stores verified foreign events in evidence. A conflicting signed history discovered during retention rolls back partial proof writes and commits only the audit record.

One import row binds the certificate ID to the local acceptance event. One acknowledgement row binds the export ID to both the receipt and local acknowledgement event. Unique keys and serialized writer transactions ensure one effect. The import and acknowledgement IDs are the peer protocol's retry keys. A repeated request reconstructs its reply from immutable records. No writer lock spans transport I/O.

## Phase 5 journal intake

Validate every submitted string against the canonical representation and the registry. The manifest digest, origin and sequence determine exactly one event ID for the fixed epoch. Enforce exact dependency references, including the calculated previous ID. Reject self-dependencies. Compare both buffered and accepted content before insertion. Exact duplicates are inert. Preserve the first known version and quarantine differing submissions by raw SHA-256 fingerprint. Never admit a new local-origin record through the observation path.

Replay from grants with a priority queue of ready events ordered by origin, epoch and sequence. Validate the predecessor hash, explicit causes, amount, lifecycle and debit guards before applying each effect in memory. Move ready records to evidence. Leave unresolved records in buffered_events with no effect. Detect dependency cycles and quarantine invalid transitions. Invalid events cannot unblock descendants. Persist these decisions together. A validated transfer proof can also resolve buffered dependencies.

The quarantine audit table is append-only and outside the signed domain history. Repeated submissions of the same bytes produce one audit entry. Conflicting histories are outside the trusted-writer model. Quarantine preserves evidence but cannot determine which signer history is legitimate. Determinism applies to the same conflict-free event set.

Reconstruction uses no idempotency responses or materialized balances as inputs. A separate comparison checks the local balance, reservation rows, exports, accepted imports and acknowledged receipts in one SQLite snapshot. Stored event signatures and indexes are rechecked. Replay and observation intake never fund an account or acknowledge an export. A signed preparation seen in evidence can only be credited through a separate local acceptance transaction.

## Recovery and convergence

Send only after durable preparation. On timeout or restart resend the identical certificate until a matching receipt commits. Before preparation commit a crash leaves no debit. Before acceptance commit a crash leaves only the debit. After acceptance commit even a lost reply leaves one credit. Before acknowledgement commit recover by retry. After it stop retrying. Never refund, cancel or discard unresolved exports.

## Phase 6 anti-entropy

Sign canonical JSON containing sender, destination, manifest digest, kind, sequences and events, prefixed with ASCII PARADOX/v1/sync/. Exclude the signature field from signing. Reject unknown peers, wrong destinations, different manifests, malformed ranges and invalid signatures. Each origin has fixed epoch 1.

1. Probe each configured peer. The summary reports the last contiguous applied sequence per origin, starting at zero. It excludes unresolved and quarantined records.
2. For every remote origin whose advertised sequence exceeds the local prefix h, fetch from h+1 through at most h+64. A peer can relay the signed history of other origins. Never import a replacement for the local origin.
3. Verify the signed batch, check origin and sequence continuity, and pass events through canonical signature, dependency and lifecycle checks. Replaying old summaries or duplicate batches cannot move a cursor backwards or alter local rights.
4. Repeat pulls. A missing cross-origin dependency keeps the affected prefix stationary until the cause arrives. Summaries derive from durable history. No sender acknowledgement follows from observing a receipt during journal exchange.

Given finite conflict-free histories, recovered nodes, recurring pulls across a connected bidirectional topology and eventual successful delivery of every requested range, induction over the causal order yields identical projections. Permanent partitions and permanently missing causes prevent that conclusion. Agreement of local prefixes alone does not establish freshness.
