"""Predefined workloads. Repeat seeds reproduce demand, not additional observations."""

import argparse
import json
from pathlib import Path

from benchmarks.config import Experiment
from benchmarks.runner import ROOT, run, save

PROFILES = ("connected", "intermittent", "isolated")
SEEDS = tuple(range(1101, 1113))


def design(profile: str) -> Experiment:
    if profile not in PROFILES:
        raise ValueError("unknown profile")
    spec = json.loads((ROOT / "benchmarks/paired.json").read_bytes())
    spec["seeds"] = SEEDS
    spec["choices"] = {
        "a1": [2, 3, 4],
        "c1": [2, 3, 4],
        "a2": [2, 3, 4, 5],
        "c2": [2, 3, 4, 5],
        "a3": [1, 2, 3],
        "c3": [1, 2, 3],
        "offline": [1, 2],
        "b1": [1, 2, 3],
    }
    if profile == "connected":
        spec["actions"] = [
            a for a in spec["actions"] if a["op"] not in ("link", "crash", "restart")
        ]
    if profile == "isolated":
        spec["actions"] = [
            a for a in spec["actions"] if not (a["op"] == "link" and a["at"] == 3)
        ]
    return Experiment.model_validate_json(json.dumps(spec))


def collect(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    plan = {p: design(p) for p in PROFILES}
    save(out / "design.json", {p: c.model_dump(mode="json") for p, c in plan.items()})
    for p, config in plan.items():
        print(f"Starting {p}", flush=True)
        rows = run(config, out / p)
        print(f"Saved {len(rows)} rows for {p}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    collect(parser.parse_args().out)
