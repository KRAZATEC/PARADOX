"""Run the local simulated benchmark matrix."""

import argparse
from pathlib import Path

from benchmarks.config import Experiment
from benchmarks.runner import run


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    config = Experiment.model_validate_json(args.config.read_bytes())
    if args.out.exists():
        parser.error("choose a new output directory to preserve previous runs")
    rows = run(config, args.out)
    for r in rows:
        print(
            r["run_id"],
            r["label"],
            "fulfilled",
            r["fulfilled_units"],
            "violations",
            r["invariant_violations"],
            "converged",
            r["converged"],
        )


if __name__ == "__main__":
    main()
