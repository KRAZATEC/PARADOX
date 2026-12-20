# Escrow accounting

For one trusted cluster and resource, Q and all grants are integers in [0, 2^63−1] to fit SQLite. Each registered node has exactly one grant g_i, possibly zero. U = Q − Σg_i ≥ 0 is immutable. Initially A_i = g_i and R_i = C_i = 0.

Let T be the map of committed preparations and D the set of destination acceptances in the same consistent cut. D ⊆ dom(T). Each preparation fixes one source, distinct destination and positive amount x_t. P = Σ over t in dom(T) ∖ D of x_t. Sender receipt knowledge is a subset of D and contributes no term.

    U + Σ_i (A_i + R_i + C_i) + P = Q

Each term is nonnegative. Count each authority once. A stronger local check equates A_i + R_i + C_i with g_i plus accepted imports minus all prepared exports. R and C should also equal sums of open and committed reservations respectively.

## Allocation and conservation

For static nonnegative integer weights w_i with positive sum W, write Q w_i = W q_i + r_i where 0 ≤ r_i < W. Then Q − Σq_i = Σr_i / W is an integer in [0,n). Adding one to that many largest remainders exhausts exactly Q. If W is zero, use w_i = 1 for all members. This construction is applied only before genesis.

For adaptive decisions let F_i be the local target, b_i the safety buffer and I_i the estimate of inbound rights absent from a destination report. Bound proposed outgoing quantity by max(0, A_i − F_i − b_i) and incoming quantity by max(0, F_i − A_i − I_i) within a plan. After choosing x for an edge, subtract x from that donor's remaining surplus and the destination's remaining deficit. This preserves both bounds and exhausts at least one endpoint each iteration. Neither estimate is authoritative. Independent plans can oversupply a recipient. Each effective debit must still pass the existing transactional prepare guard. See the [decision rules](../docs/allocation.md).

## Inductive argument

In the refined TLC instance, each fixed transfer t has one bit of preparation and a credit count c_t. With duplicate suppression, c_t is 0 or 1 and c_t ≤ prepared_t. Thus P counts prepared IDs whose credit count is zero. Per-node attribution requires available plus open and committed units plus all prepared exports to equal the initial grant plus once-accepted imports. The negative control intentionally permits a second credit to demonstrate failure of that bound. See the [recorded witness](../formal/README.md).

For Phase 6 let h_i(o) denote node i's highest causally applied contiguous sequence for origin o. A pull from j requests the next page beginning at h_i(o)+1 when h_j(o) is larger. Duplicate batches leave h unchanged. Accepted prefixes grow monotonically under the durable-storage assumption. If a finite history has a missing event, consider a minimal missing event in causal order. Once a neighbor advertises it and a page containing it arrives, every prerequisite is available. Repeated successful pulls along connected routes propagate each prefix by induction. This argument assumes finite valid histories, recurring rounds, recovery and eventual delivery. It gives no bound under unbounded loss.

Summary and range traffic changes no authoritative term in the conservation equation. The discrete-event observer samples each changed node after its atomic action. Other nodes cannot change concurrently in virtual time. A stopped node retains its last durable sample. These complete cuts are available to the simulator only.

For Phase 5, replay starts at the grant vector and adds only events whose causes are already in the prefix. Each ready choice preserves the same conservation equation. Same-origin actions are serialized by predecessor links. Actions at different origins that share a transfer are ordered by preparation, acceptance and receipt dependencies. Independent ready actions therefore give the same final balances. The deterministic tie-break also fixes the serialized order. This argument assumes one valid history per origin. A missing suffix can leave the prefix internally consistent and globally stale.

For a quiescent Phase 4 cut, T comes from the union of authoritative exports and D from authoritative imports. The acknowledgement table only tracks what the sender has learned. An acceptance carried in a proof can appear on multiple nodes as evidence. Never count evidence rows, signed copies or retry queue length in P.

Reservation, commit and cancel move equal quantities between two local buckets. Preparation subtracts x from A and adds x to P. First acceptance removes x from P and adds x to the destination A. Guards bound all debits. Duplicate effects, receipt recording, communication and crash recovery leave the sum fixed under durable atomic commits. This argument assumes correct implementations and unique histories. Conservation alone cannot detect attribution errors.

A consistent cut includes every causal predecessor of each included event. Missing authorities, stale samples or inconsistent cuts give UNKNOWN/STALE. Only a complete fresh consistent cut can yield VERIFIED or VIOLATED for the conservation equation. Never add replicated balances.
