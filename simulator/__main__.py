"""Run a reproducible trace from the command line."""

import argparse
import json
from pathlib import Path

from simulator.engine import Simulation
from simulator.network import Scenario


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario", type=Path)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument(
        "--policy",
        choices=("greedy", "pard"),
        help="Override the adaptive policy in a configured scenario",
    )
    args = parser.parse_args()
    scenario = Scenario.model_validate_json(args.scenario.read_bytes())
    if args.policy:
        if scenario.adaptive is None:
            parser.error("--policy requires a scenario with adaptive settings")
        settings = scenario.adaptive.model_copy(update={"policy": args.policy})
        scenario = scenario.model_copy(update={"adaptive": settings})
    with Simulation(scenario) as sim:
        sim.resume()
        sim.run()
        result = sim.result()
        if not args.trace:
            result.pop("trace")
        print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
