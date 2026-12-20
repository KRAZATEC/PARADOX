# Implementation gates

Advance only after the current checks pass and the status log records results, reproduction steps and limitations.

1. Scaffold all work areas, specify trust and transitions, implement immutable domain values and conservation checks. Pass pytest including generated cases, Ruff, strict mypy and a finite TLC smoke model.
2. Boot three independent FastAPI processes. Verify separate SQLite files, identity binding, repeat initialization and rejection of changed genesis.
3. Implement transactional reservations with signed local events. Test competing writers, retries, lifecycle races and crash atomicity.
4. Exercise certificate and receipt persistence, all crash boundaries, forgery rejection and lost acknowledgements.
5. Complete journal quarantine, causal buffering and deterministic reconstruction. Compare replay with authoritative state.
6. Add anti-entropy and deterministic fault scheduling. Run the full isolation and recovery scenario below and randomized state machines with checks after each transition.
7. Compare deterministic equal, largest remainder, greedy and PARD decisions. Test fairness edge cases.
8. Export paired B0–B5 runs and refine TLC bounds and identities. Record counterexamples.
9. Deliver eleven control center views against live APIs. Test accessibility, stale states, Vitest and Playwright flows.
10. Exercise real Docker process kills and replay debugging. Profile and improve visualization.
11. Repeat controlled experiments and regression suites. Preserve raw observations and uncertainty.
12. Verify clean checkout reproduction, SDK, research report and release demo.

## Integration scenario for phases 6 and 10

Isolate A, B and C with four units each. Reserve four singles at A, reject its fifth, reserve three at B and four at C. Check eleven reserved and only B holding one available. Heal, prepare B to A, deliver twice and lose the receipt in transit. Verify one credit, no sender reuse and zero in transit. Restart both endpoints, retry and synchronize until every projection agrees. Check conservation throughout.
