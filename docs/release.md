# Local release candidate 1.0.0-rc.1

Python uses 1.0.0rc1 for the same candidate. The MIT license applies to original PARADOX source. Dependencies retain their own licenses. Neither the archive nor the wheel bundles installed dependencies. This is research software for trusted local experiments. Read the [threat model](../research/threat_model.md) before starting services.

## Build and verify

Use a new destination and the locked toolchain in the [root guide](../README.md). From the project root in PowerShell run

```powershell
uv sync --locked --python 3.13
uv run --locked python -m scripts.demo --out data/release-demo.json
uv run --locked python -m scripts.release --out release
Get-Content release/SHA256SUMS | ForEach-Object {
    $expected, $name = $_ -split '  ', 2
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path release $name)).Hash -ne $expected) {
        throw "Checksum mismatch for $name"
    }
}
```

The builder reads the reviewed scripts/source-files.txt allowlist, writes a source ZIP with fixed entry timestamps and builds the wheel from a fresh extraction. Review the list and file contents whenever adding files. No Git history, compiled frontend, keys, virtual environments, databases, benchmark runs or development caches are required. The checksums detect file changes relative to this manifest. They are unsigned.

Extract the ZIP into an empty path and repeat the demo and [root checks](../README.md#reproduce-on-windows) from its top-level folder. Run the [wheel smoke test](sdk.md#verify-an-installed-wheel) separately. Use Docker Desktop with Linux containers for process recovery. The live control center requires a frontend build. The [CI workflow](../.github/workflows/checks.yml) runs on pushes and pull requests and contains no publishing job.

## Demo checkpoints

The simulation uses seed 614 and fully isolated initial grants of four units each. It rejects A's fifth reservation, transfers B's one spare unit to A, delivers the certificate twice, drops both receipts, rejects reuse, simulates crashes and retries from the recovered outbox. A second run must reproduce the complete result. The command fails on any checkpoint error and never overwrites an existing trace.

Expected final state is A with one available and four reserved, B with three reserved, C with four reserved, no pending receipt and zero in transit. The check count is 104 at virtual tick 30. The canonical trace SHA-256 is `aa7be30def59805d27f2683c6e7d067a5482b157a5d04035bb9be4e4f40467d9`. The deterministic test identities are unsafe for operational use.

## Release boundary

The scripts produce local artifacts only. No Git tag, repository push, package registry upload or public distribution is part of this procedure. Review provenance, license and the [status log](../IMPLEMENTATION_STATUS.md) before choosing to distribute a candidate. Existing local stores should retain their manifest, key and complete database. Never initialize a replacement for an unavailable authority.
