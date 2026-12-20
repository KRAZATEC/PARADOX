"""Run the three-authority scenario twice, checking outcomes before exporting."""

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from backend.journal.local import encode
from simulator.engine import Simulation
from simulator.network import Scenario

TRACE = Path(__file__).resolve().parents[1] / "simulator" / "acceptance.json"


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def demonstrate() -> dict[str, Any]:
    scenario = Scenario.model_validate_json(TRACE.read_bytes())
    with Simulation(scenario) as sim:
        sim.resume()
        sim.run(2)
        check([b.reserved for b in sim.cut.balances] == [4, 3, 4], "unexpected admissions")
        check([b.available for b in sim.cut.balances] == [0, 1, 0], "unexpected spare rights")
        sim.run(4)
        check(sim.cut.in_transit == 1, "preparation was not debited")
        sim.run(10)
        trace = sim.network.trace
        check(
            sum(e["event"] == "deliver" and e.get("kind") == "certificate" for e in trace) == 2,
            "expected two certificate deliveries",
        )
        check(
            sum(e["event"] == "drop" and e.get("kind") == "receipt" for e in trace) == 2,
            "expected two lost receipts",
        )
        check(
            [e["key"] for e in trace if e.get("result") == {"error": "insufficient_rights"}]
            == ["r4", "reuse"],
            "denial sequence changed",
        )
        check(
            len(sim.cut.accepted) == 1 and not sim.cut.acknowledged and sim.cut.in_transit == 0,
            "unexpected import or acknowledgement",
        )
        sim.run(11)
        check(not sim.nodes["A"].online and not sim.nodes["B"].online, "crash missing")
        sim.run(12)
        check(sim.nodes["B"].transfers.pending() == list(sim.cut.accepted), "outbox lost")
        sim.run()
        check(sim.converged() and sim.cut.acknowledged == sim.cut.accepted, "recovery failed")
        check([b.available for b in sim.cut.balances] == [1, 0, 0], "final balance mismatch")
        result = sim.result()
        with sim.replay() as repeat:
            repeat.resume()
            repeat.run()
            check(result == repeat.result(), "nondeterministic replay")
        result["trace_sha256"] = hashlib.sha256(encode(trace).encode()).hexdigest()
        result["replay_matched"] = True
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="New JSON file including the full trace")
    args = parser.parse_args()
    result = demonstrate()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(result, file, sort_keys=True, indent=2)
            file.write("\n")
    result.pop("trace")
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
