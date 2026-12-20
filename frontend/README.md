# frontend

Follow the [root setup](../README.md#local-control-center). The production build is served by FastAPI. Launching Vite alone has no authenticated API. The default Playwright channel is msedge. Set PLAYWRIGHT_CHANNEL to chrome for installed Chrome.

## Explore the experiment

The deterministic opening workload uses seed 707, five equal grants of 200 seats, committed purchases, open reservations and one B to C transfer. Everything visible comes from the running experiment. Time is measured in virtual ticks. Speed depends on the host.

1. **Overview** shows the authoritative cut and separate replica status. Drag nodes, zoom or choose a node in the balance table with Enter. The stacked bars show available, reserved and consumed shares of each node's holdings.
2. **Network Atlas** draws one line per pair. Red dashes denote at least one disconnected direction. Amber dots indicate an impaired profile. Check the directed list for exact settings. Packet motion replays observed deliveries. It is decorative and can be disabled.
3. **Node Explorer** shows signed local history and open holds. **Resource Ledger** supports immediate reservations, commits and cancellations. Each click submits a new command. Check the journal before resubmitting after a connection failure.
4. **Transfer Center** prepares durable transfers. Queue a sync round to retry pending certificates, then Play to deliver. Acceptance removes units from transit even if a receipt is missing.
5. **Partition Lab** replaces one directed profile at a time. Disconnect both directions for a two-way cut. Restore resets to a one-tick reliable channel. Crash and restart close and reopen the simulated store. Inspect the last 250 trace records. Step pauses and executes one queued item. Play with an empty queue schedules a fresh round. Playback pauses on drain.
6. **Reconciliation Explorer** shows missing event IDs by origin and sequence. Repeat sync after healing until replay agrees. A replica may be behind while the simulator still sees a complete authoritative cut.
7. **Adaptive Optimizer** broadcasts demand, then runs PARD on a selected donor. Play to process generated preparations. Send them through a sync round.
8. **Research Lab** runs the separate three-node Phase 8 paired workload with configurable seed, capacity and EMA weight. B1 is intentionally unsafe. Stay on the page for the results. JSON and CSV cover metrics. The full bundle remains under data/lab-*.
9. **Event Inspector** searches serialized signed events and follows dependency links. **Settings** persists reduced motion locally and respects system preferences.

Use Tab and Enter for navigation. The node table and directed link list provide alternatives to the canvas. The automated accessibility scan covers the overview and does not certify complete accessibility.

## Replay debugger

In Partition Lab, apply a link fault, queue a sync round and step through delivery. Choose **Replay snapshot**. The server freezes the current interactive prefix and re-executes it with independent temporary SQLite stores. Use Home, End and arrows on the slider, previous or next frame, or **Next fault** to find a link change, crash, restart or dropped message. Compare the historical bars and numeric changes with the preceding frame. Expand a frame for its blocked links and trace records.

Frame zero represents the completed opening workload. Only the first 1,000 interactive transitions of the controller session are retained. Replay stops at the first fingerprint mismatch. Live controls and the top status strip always describe the live simulation. Historical offline balances are cached. Replay is read-only and session-local. It does not rewind the live cluster or reconstruct Docker process timing.
