# Protocol guide

Read the [transition and encoding contract](../research/protocol_specification.md), [conservation argument](../research/mathematical_model.md) and [trust assumptions](../research/threat_model.md) together.

A sender can observe an outstanding retry after the receiver has already spent the import. Report pending acknowledgement separately. Compute in-transit quantity from matched preparation and acceptance IDs across a consistent cut. Never infer it from sender timeouts.

The [journal API](api_reference.md#journal) reconstructs the known causal prefix. A complete transfer proof must be immediately verifiable. General journal intake instead holds out-of-order records across restarts. Audit and buffered rows have no balance effects. Inspect the replay report for missing dependencies and local discrepancies before interpreting a projection.
