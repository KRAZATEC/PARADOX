"""Run paired policies and preserve their exact inputs and measured outputs."""

import csv
import hashlib
import json
import platform
import sqlite3
import subprocess
import sys
import tomllib
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any

from benchmarks.config import LABELS, Experiment, digest
from benchmarks.measure import control, escrow
from simulator.engine import Violation

ROOT = Path(__file__).resolve().parents[1]


def provenance() -> dict[str, Any]:
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        revision = None
    source = hashlib.sha256()
    for folder in ("backend", "simulator", "benchmarks"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            source.update(
                path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes()
            )
    return dict(
        git_revision=revision,
        mode="simulated",
        time_unit="virtual_tick",
        python=sys.version,
        platform=platform.platform(),
        sqlite=sqlite3.sqlite_version,
        project=tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"],
        lock_sha256=hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
        source_sha256=source.hexdigest(),
        packages={
            p: version(p)
            for p in (
                "sqlalchemy",
                "pydantic",
                "cryptography",
                "alembic",
                "fastapi",
                "httpx",
                "uvicorn",
            )
        },
    )


def save(path: Path, data: object) -> None:
    path.write_text(
        json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def run(config: Experiment, directory: Path) -> list[dict[str, Any]]:
    directory.mkdir(parents=True, exist_ok=False)
    parameters = config.model_dump(mode="json")
    meta = provenance()
    save(directory / "config.json", parameters)
    save(directory / "versions.json", meta)
    rows: list[dict[str, Any]] = []
    for seed in config.seeds:
        trace = config.freeze(seed)
        actions = [a.model_dump(mode="json") for a in trace]
        trace_id = digest(actions)
        save(directory / f"trace-{seed}.json", actions)
        for policy in LABELS:
            run_id = f"{seed}-{policy}"
            try:
                if policy in ("B0", "B1"):
                    metrics = control(config, policy, trace)
                else:
                    metrics, samples = escrow(config, seed, policy, trace)
                    save(directory / f"samples-{run_id}.json", samples)
            except Exception as exc:
                save(
                    directory / "failure.json",
                    dict(
                        run_id=run_id,
                        error=type(exc).__name__,
                        detail=str(exc),
                        completed=rows,
                        invariant_violations=1 if isinstance(exc, Violation) else None,
                    ),
                )
                raise
            rows.append(
                dict(
                    run_id=run_id,
                    seed=seed,
                    mode="simulated",
                    trace_sha256=trace_id,
                    config_sha256=digest(parameters),
                    source_sha256=meta["source_sha256"],
                    **asdict(metrics),
                )
            )
    save(directory / "results.json", rows)
    with (directory / "results.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return rows
