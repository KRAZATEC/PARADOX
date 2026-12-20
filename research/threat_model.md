# Trust boundary

An operator distributes a trusted immutable manifest and binds each authorized identity to one Ed25519 public key. Assume a single honest writer history per identity, durable atomic local commits and no key compromise. Crashes may discard volatile work. Links may delay, drop, reorder, replay, duplicate or corrupt traffic. Reject invalid signatures and identities before use.

Safety does not require connected peers. Progress of an unresolved transfer requires eventual recovery, repeated sends and eventual delivery of dependencies and receipts. Permanent loss can strand rights. Disk loss, malicious rollback, cloned writers and Byzantine nodes are outside scope. Signatures authenticate statements but cannot enforce an authorized signer's software rules.

Keep keys outside the repository. Startup checks that the local Ed25519 private key derives the registered public key. The operator authenticates the manifest out of band. The digest detects changes after initialization. Phase 3 signs local events and uses a node-wide bearer token for loopback writes. Tokens carry full command authority and provide no per-user isolation. The database and process environment must be private. Never provision a second home for an existing identity or reuse a lost identity to issue fresh grants.

Local read endpoints bind to loopback. A configured write token enables receipt processing and outgoing retries. The peer route authenticates signed certificates directly. Anyone holding a valid certificate can redeliver it, but cannot change the recipient or obtain a second credit. Clients cannot supply arbitrary destination URLs. The operator maps member IDs to loopback ports. The local HTTP lab has no confidentiality or denial-of-service protection. Full ancestry can expose prior operations to authorized peers and increase verification costs. Do not publish the ports.

Future administration and fault controls require authentication. Validate bounded input, parameterize SQL and keep credentials out of logs.

Synchronization uses a separate signature prefix and checks the manifest and both endpoints. Registered peers may read and relay signed history. Replayed pull requests can cost work. Old summaries cannot lower an applied prefix. History is unencrypted and the local lab has no rate limiter. Simulator credentials are deterministic, publicly reproducible test material. The simulator generates them in memory and never uses production homes or connects to HTTP peers.
