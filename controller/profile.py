"""Wall-clock microbenchmark for rendering an unchanged simulation snapshot."""

import json
import time
from statistics import median

from controller.lab import Lab


def main() -> None:
    lab = Lab()
    try:
        reference = lab.state
        for invalidate in (True, False):
            samples = []
            for _ in range(20):
                if invalidate:
                    lab.revisions.clear()
                start = time.perf_counter_ns()
                view = lab.snapshot()
                wire = json.dumps(view, separators=(",", ":")).encode()
                samples.append((time.perf_counter_ns() - start) / 1e6)
                if view != reference:
                    raise RuntimeError("observation changed while paused")
            print(
                json.dumps(
                    dict(
                        mode="forced refresh" if invalidate else "cached",
                        wall_median_ms=median(samples),
                        bytes=len(wire),
                        runs=len(samples),
                    )
                )
            )
    finally:
        lab.sim.close()


if __name__ == "__main__":
    main()
