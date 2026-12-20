import csv
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from benchmarks.config import LABELS, Experiment, digest
from benchmarks.measure import control, escrow
from benchmarks.runner import run
from simulator.network import Action, Link

EXAMPLE = Path(__file__).parents[1] / "benchmarks" / "paired.json"


def experiment(*actions: Action, horizon: int = 20) -> Experiment:
    return Experiment(
        capacity=4,
        weights={"A": 1, "B": 1},
        seeds=(9,),
        coordinator="A",
        actions=actions,
        heal_at=0,
        horizon=horizon,
    )


def test_controls() -> None:
    config = experiment(
        Action(at=0, op="link", node="B", peer="A", link=Link(duplicate=1.0)),
        Action(at=1, op="reserve", node="B", key="remote", amount=3),
        Action(at=4, op="reserve", node="A", key="local", amount=2),
    )
    b0 = control(config, "B0", config.actions)
    assert b0.messages == 3 and b0.p95_latency_ticks == 2
    assert b0.accepted_requests == 1 and b0.fulfilled_units == 3
    assert b0.completed_requests == 2 and b0.local_availability == 0.5
    assert b0.duplicate_effects == 0 and b0.invariant_violations == 0
    unsafe = control(config, "B1", config.actions)
    assert unsafe.unsafe and "UNSAFE" in unsafe.label
    assert unsafe.fulfilled_units == 5 and unsafe.overallocated_units == 1
    assert unsafe.invariant_violations == 1 and unsafe.replication_lag_events is None


def test_lost_response_preserves_admission() -> None:
    cfg = experiment(
        Action(at=0, op="link", node="A", peer="B", link=Link(enabled=False)),
        Action(at=1, op="reserve", node="B", amount=2, key="x"),
    )
    m = control(cfg, "B0", cfg.actions)
    assert m.acceptance_ratio == 1 and m.completed_requests == 0
    assert m.p95_latency_ticks is None and m.fulfilled_units == 2


def test_unfinished_and_no_demand() -> None:
    cfg = experiment(
        Action(at=1, op="reserve", node="B", key="ok"),
        Action(at=2, op="crash", node="A"),
        Action(at=3, op="reserve", node="A", key="offline"),
    )
    m, series = escrow(cfg, 9, "B2", cfg.actions)
    assert m.requested_units == 2 and m.fulfilled_units == 1 and m.fairness == 0.5
    assert m.replication_lag_events == 1 and not m.converged
    assert m.recovery_ticks is None and m.convergence_ticks is None
    assert series[-1]["recovered"] is False
    empty, _ = escrow(experiment(), 9, "B2", ())
    assert empty.fairness is empty.p95_latency_ticks is empty.acceptance_ratio is None


def test_paired_exports(tmp_path: Path) -> None:
    cfg = Experiment.model_validate_json(EXAMPLE.read_bytes())
    assert cfg.freeze(17) != cfg.freeze(42)
    assert cfg.freeze(17) == cfg.freeze(17)
    cfg = cfg.model_copy(update={"seeds": (17,)})
    out = tmp_path / "paired"
    rows = run(cfg, out)
    with pytest.raises(FileExistsError):
        run(cfg, out)
    assert Experiment.model_validate_json((out / "config.json").read_bytes()) == cfg
    assert rows == json.loads((out / "results.json").read_text())
    with (out / "results.csv").open(newline="") as stream:
        csv_rows = list(csv.DictReader(stream))
    assert [r["policy"] for r in rows] == list(LABELS)
    assert len(csv_rows) == 6
    frozen = json.loads((out / "trace-17.json").read_text())
    for row, encoded in zip(rows, csv_rows, strict=True):
        assert encoded == {k: "" if v is None else str(v) for k, v in row.items()}
        assert row["trace_sha256"] == digest(frozen) and row["seed"] == 17
        assert row["offered_requests"] == 8 and row["requested_units"] == 22
        assert row["duplicate_effects"] == 0
        assert bool(row["invariant_violations"]) == row["unsafe"]
    for r in rows[2:]:
        assert r["converged"] and r["replication_lag_events"] == 0
        assert r["peak_lag_events"] > 0 and r["recovery_ticks"] > 0
        assert r["sqlite_bytes"] > 0 and r["storage_overhead_bytes"] >= 0
        assert r["pending_transfer_units"] == 0 and r["pending_ack_count"] == 0
        assert r["fulfilled_units"] <= cfg.capacity
    assert rows[4]["peak_pending_units"] == rows[5]["peak_pending_units"] == 3
    assert rows[4]["fulfilled_units"] == 11 and rows[5]["fulfilled_units"] == 12
    meta = json.loads((out / "versions.json").read_text())
    assert meta["source_sha256"] == rows[0]["source_sha256"] and meta["packages"]["sqlalchemy"]


def test_invalid_pairing() -> None:
    with pytest.raises(ValidationError):
        experiment(Action(at=1, op="link", node="B", peer="A", link=Link(loss=0.5)))
    with pytest.raises(ValidationError):
        experiment(
            Action(at=1, op="reserve", node="B", key="x"),
            Action(at=2, op="reserve", node="B", key="x"),
        )
    with pytest.raises(ValidationError):
        experiment(Action(at=30, op="reserve", node="B", key="x"))


def test_failure_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object) -> None:
        raise RuntimeError("injected failure")

    monkeypatch.setattr("benchmarks.runner.escrow", fail)
    out = tmp_path / "failed"
    with pytest.raises(RuntimeError, match="injected"):
        run(experiment(), out)
    failure = json.loads((out / "failure.json").read_text())
    assert failure["run_id"] == "9-B2" and len(failure["completed"]) == 2
    assert not (out / "results.json").exists()
