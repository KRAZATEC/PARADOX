# benchmarks

Run the six simulated policies from the repository root. Use a fresh destination for each invocation.

```powershell
uv run --locked python -m benchmarks benchmarks/paired.json --out data/paired-example
uv run --locked pytest -q tests/test_benchmarks.py
```

The [experiment guide](../docs/benchmarking.md) defines inputs, outputs, safety assumptions and metric units. B1 is intentionally unsafe and confined to the benchmark process.
