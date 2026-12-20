"""Paired estimates and integrity checks for the fixed Phase 11 experiment."""

import argparse
import csv
import hashlib
import json
import math
import random
from dataclasses import fields
from pathlib import Path
from statistics import fmean
from typing import Any

from benchmarks.config import LABELS, Experiment, digest
from benchmarks.measure import Metrics
from benchmarks.runner import save
from research.report import render
from research.study import PROFILES, design

Row = dict[str, Any]
REPLICATES = 10_000
BOOTSTRAP_SEED = 711
METRICS = [f.name for f in fields(Metrics) if f.name not in ("policy", "label", "unsafe")]


def require(condition: bool, detail: str) -> None:
    if not condition:
        raise ValueError(detail)


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def check_rows(cfg: Experiment, rows: list[Row]) -> dict[tuple[int, str], Row]:
    indexed = {(r["seed"], r["policy"]): r for r in rows}
    expected = {(s, p) for s in cfg.seeds for p in LABELS}
    require(
        len(rows) == len(expected) and set(indexed) == expected, "missing or duplicate pair"
    )
    config_id = digest(cfg.model_dump(mode="json"))
    for seed in cfg.seeds:
        actions = cfg.freeze(seed)
        trace = digest([a.model_dump(mode="json") for a in actions])
        offers = [a.amount for a in actions if a.op == "reserve"]
        for p in LABELS:
            row = indexed[seed, p]
            key = f"{seed}-{p}"
            require(
                row["run_id"] == key
                and row["mode"] == "simulated"
                and row["trace_sha256"] == trace
                and row["config_sha256"] == config_id
                and row["offered_requests"] == len(offers)
                and row["requested_units"] == sum(offers)
                and row["unsafe"] is (p == "B1")
                and row["label"] == LABELS[p],
                f"unpaired or mislabeled {key}",
            )
            require(row["duplicate_effects"] == 0, f"duplicate effects {key}")
            if p != "B1":
                require(
                    row["invariant_violations"] == row["overallocated_units"] == 0
                    and 0 <= row["fulfilled_units"] <= min(cfg.capacity, sum(offers)),
                    f"unsafe allocation {key}",
                )
            if p not in ("B0", "B1"):
                require(
                    row["converged"] is True
                    and row["recovery_ticks"] is not None
                    and row["pending_transfer_units"]
                    == row["pending_ack_count"]
                    == row["replication_lag_events"]
                    == 0,
                    f"unfinished {key}",
                )
    return indexed


def interval(values: list[float]) -> Row:
    """Nearest-rank percentiles of resampled means of within-seed differences."""
    if not values:
        raise ValueError("empty comparison")
    rng = random.Random(BOOTSTRAP_SEED)
    means = sorted(fmean(rng.choices(values, k=len(values))) for _ in range(REPLICATES))
    return dict(
        n=len(values),
        mean=fmean(values),
        lower=means[REPLICATES * 25 // 1000 - 1],
        upper=means[REPLICATES * 975 // 1000 - 1],
        positive=sum(x > 0 for x in values),
        zero=values.count(0),
        negative=sum(x < 0 for x in values),
    )


def summarize(profile: str, cfg: Experiment, rows: list[Row]) -> tuple[list[Row], list[Row]]:
    indexed = check_rows(cfg, rows)
    summaries = []
    differences = []
    for p in LABELS:
        for metric in METRICS:
            values = [
                indexed[s, p][metric] for s in cfg.seeds if indexed[s, p][metric] is not None
            ]
            require(all(math.isfinite(x) for x in values), "non-finite metric")
            summaries.append(
                dict(
                    profile=profile,
                    policy=p,
                    unsafe=p == "B1",
                    metric=metric,
                    n=len(values),
                    missing=len(cfg.seeds) - len(values),
                    mean=fmean(values) if values else None,
                    minimum=min(values, default=None),
                    maximum=max(values, default=None),
                )
            )
        if p in ("B1", "B5"):
            continue
        for metric in ("fulfilled_units", "fairness", "messages", "acceptance_ratio"):
            deltas = [indexed[s, "B5"][metric] - indexed[s, p][metric] for s in cfg.seeds]
            differences.append(
                dict(profile=profile, contrast=f"B5-{p}", metric=metric, **interval(deltas))
            )
    return summaries, differences


def manifest(folder: Path) -> dict[str, str]:
    return {
        path.relative_to(folder).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def verify_repeat(original: Path, repeat: Path) -> dict[str, str]:
    require(not original.samefile(repeat), "repeat must be separate")
    left = manifest(original)
    right = manifest(repeat)
    changed = [k for k in sorted(left.keys() | right.keys()) if left.get(k) != right.get(k)]
    require(not changed, f"repeat mismatch {changed}")
    return left


def export(folder: Path, name: str, rows: list[Row]) -> None:
    save(folder / f"{name}.json", rows)
    with (folder / f"{name}.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def analyze(original: Path, repeat: Path, out: Path) -> None:
    hashes = verify_repeat(original, repeat)
    plan = read(original / "design.json")
    provenance = read(original / PROFILES[0] / "versions.json")
    summaries = []
    differences = []
    all_rows = []
    for profile in PROFILES:
        cfg = design(profile)
        folder = original / profile
        require(
            plan[profile] == read(folder / "config.json") == cfg.model_dump(mode="json")
            and read(folder / "versions.json") == provenance,
            "design or environment changed",
        )
        rows = read(folder / "results.json")
        stats, paired = summarize(profile, cfg, rows)
        with (folder / "results.csv").open(encoding="utf-8", newline="") as stream:
            expected = [{k: "" if v is None else str(v) for k, v in r.items()} for r in rows]
            require(list(csv.DictReader(stream)) == expected, "raw CSV mismatch")
        for r in rows:
            require(r["source_sha256"] == provenance["source_sha256"], "source mismatch")
            require(
                digest(read(folder / f"trace-{r['seed']}.json")) == r["trace_sha256"],
                "trace mismatch",
            )
            if r["policy"] not in ("B0", "B1"):
                require(bool(read(folder / f"samples-{r['run_id']}.json")), "empty series")
            all_rows.append(dict(profile=profile, **r))
        summaries.extend(stats)
        differences.extend(paired)
    require(
        any(r["unsafe"] and r["overallocated_units"] > 0 for r in all_rows),
        "negative control failed to expose overbooking",
    )
    out.mkdir(parents=True, exist_ok=False)
    save(
        out / "verified.json",
        dict(
            raw_sha256=hashes,
            analysis_sha256={
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in Path(__file__).parent.glob("*.py")
            },
            replicates=REPLICATES,
            bootstrap_seed=BOOTSTRAP_SEED,
            versions=provenance,
        ),
    )
    export(out, "observations", all_rows)
    export(out, "summary", summaries)
    export(out, "paired", differences)
    (out / "index.html").write_text(render(all_rows, summaries, differences), encoding="utf-8")
    print(f"Verified {len(hashes)} files, {len(all_rows)} unique runs")
    for row in differences:
        if row["metric"] == "fulfilled_units":
            print(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("repeat", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    analyze(args.original, args.repeat, args.out)
