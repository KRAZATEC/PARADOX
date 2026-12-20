import copy
from pathlib import Path

import pytest

from benchmarks.config import Experiment
from benchmarks.runner import ROOT, run
from research.analysis import check_rows, interval, summarize, verify_repeat
from research.report import render
from research.study import PROFILES, design
from simulator.engine import Simulation


def test_common_demand_and_distinct_faults() -> None:
    profiles = [design(p) for p in PROFILES]
    for seed in profiles[0].seeds:
        offers = [tuple(a for a in cfg.freeze(seed) if a.op == "reserve") for cfg in profiles]
        assert len(set(offers)) == 1
    assert len(set(c.actions for c in profiles)) == 3
    assert not any(a.op in ("link", "crash") for a in profiles[0].actions)
    assert any(a.at == 3 and a.op == "link" for a in profiles[1].actions)
    assert not any(a.at == 3 and a.op == "link" for a in profiles[2].actions)


def test_seed_resampling() -> None:
    result = interval([-1, 0, 1])
    assert result == interval([-1, 0, 1])
    assert result["mean"] == 0 and result["lower"] == -1 and result["upper"] == 1
    assert result["positive"] == result["negative"] == result["zero"] == 1
    with pytest.raises(ValueError):
        interval([])


def test_intermittent_1106_indivisible_request() -> None:
    """Preserve the observed counterexample to a universal PARD advantage."""
    cfg = design("intermittent")
    trace = cfg.freeze(1106)
    for policy, destination, units in (("B4", "A", 10), ("B5", "C", 8)):
        with Simulation(cfg.scenario(1106, policy, trace)) as sim:
            sim.resume()
            sim.run(until=cfg.horizon)
            assert sim.converged()
            assert sum(b.reserved for b in sim.cut.balances) == units
            (transfer,) = sim.cut.prepared
            assert (transfer.sender, transfer.destination, transfer.amount) == (
                "B",
                destination,
                3,
            )
            assert (("A", "a3") in sim.reservation_ids) == (policy == "B4")


def test_paired_analysis_and_regression_guards(tmp_path: Path) -> None:
    cfg = Experiment.model_validate_json((ROOT / "benchmarks/paired.json").read_bytes())
    rows = run(cfg, tmp_path / "raw")
    summaries, paired = summarize("connected", cfg, rows)
    report = render(
        [dict(profile=p, **r) for p in PROFILES for r in rows],
        [dict(r, profile=p) for p in PROFILES for r in summaries],
        [dict(r, profile=p) for p in PROFILES for r in paired],
    )
    assert report.count("intentionally unsafe") == 3
    assert "B5-B1" not in report and "B5-B4" in report
    delta = next(
        r for r in paired if r["contrast"] == "B5-B4" and r["metric"] == "fulfilled_units"
    )
    assert delta["mean"] == delta["lower"] == delta["upper"] == 1
    null = next(r for r in summaries if r["policy"] == "B0" and r["metric"] == "recovery_ticks")
    assert null["n"] == 0 and null["missing"] == 2 and null["mean"] is None
    with pytest.raises(ValueError, match="missing or duplicate"):
        check_rows(cfg, rows[:-1] + [rows[0]])
    for k, v in (
        ("trace_sha256", "bad"),
        ("unsafe", True),
        ("duplicate_effects", 1),
        ("invariant_violations", 1),
        ("pending_ack_count", 1),
        ("converged", False),
    ):
        changed = copy.deepcopy(rows)
        changed[-1][k] = v
        with pytest.raises(ValueError):
            check_rows(cfg, changed)


def test_repeat_detects_modified_missing_and_extra_files(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        d.mkdir()
        (d / "trace").write_bytes(b"one")
    assert list(verify_repeat(a, b)) == ["trace"]
    with pytest.raises(ValueError, match="separate"):
        verify_repeat(a, a)
    (b / "trace").write_bytes(b"two")
    with pytest.raises(ValueError, match="trace"):
        verify_repeat(a, b)
    (b / "trace").rename(b / "extra")
    with pytest.raises(ValueError, match="extra"):
        verify_repeat(a, b)
