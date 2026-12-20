# Working on PARADOX

Read IMPLEMENTATION_STATUS.md and docs/roadmap.md first. Respect the requested phase scope. Run the README checks, add tests for every protocol change and record actual results and limitations before advancing.

Keep authoritative state node-local. Pass all peer traffic through the injected transport. Preserve atomic writes of effects, events, sequence and retry results. Never refund on timeout. Treat incomplete observations as unknown. Update the mathematical and formal models when semantics change.

Keep generated data, secrets and keys out of Git. Use locked environments. Separate simulated observations from real measurements.
