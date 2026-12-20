# controller

Run one worker with `uv run --locked python -m controller`. Bind only to 127.0.0.1 on port 8765. Closing the server discards temporary SQLite stores. All tabs control the same simulated experiment. Use only on a trusted workstation.

The launch URL carries a fresh random token in its fragment. The UI stores it in session storage and removes it from the address bar. HTTP commands require a Bearer token. The same-origin WebSocket receives the token as its first message. Never share the private URL or terminal output. No remote administration or persistent identity service is provided.

* POST /api/control accepts a validated operation and optional node, peer, amount, reservation ID and link profile. Actions enter the existing virtual queue at the current tick behind previously scheduled same-tick work. Peer traffic always uses the simulator transport. The controller has no spendable ledger.
* GET /stream upgrades to a WebSocket for changed snapshots and null heartbeat frames. The client marks data stale on disconnect or after four seconds of silence. Stopped nodes retain their last observation. Conservation is unknown with incomplete coverage. A simulator violation halts the experiment.
* POST /api/compare accepts seed, capacity and alpha_percent and starts one bounded benchmark at a time. Results include rows, CSV and the bundle directory name. Benchmark files accumulate until the operator removes them.

The controller reads all five authorities between simulated transitions. It recomputes journal coverage and convergence for small interactive runs. This is an observer with privileged simulation visibility. Never use its test identities or trust assumptions for a production network.
