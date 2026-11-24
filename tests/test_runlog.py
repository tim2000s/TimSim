import json

import numpy as np

from timsim import runlog
from timsim.simulation.run import simulate


def test_a_run_is_logged_with_its_days(tmp_path, monkeypatch):
    log = tmp_path / "runs.jsonl"
    monkeypatch.setenv("TIMSIM_RUN_LOG", str(log))
    simulate("adult#001", days=1, seed=3)
    (rec,) = [json.loads(x) for x in log.read_text().splitlines()]
    assert (
        rec["subject"] == "adult#001"
        and rec["seed"] == 3
        and rec["days_requested"] == 1
    )
    assert rec["days_simulated"] == 1.0
    runs, days, _ = runlog.totals(log)
    assert runs == 1 and days == 1.0


def test_a_numpy_seed_does_not_fail_the_run(tmp_path, monkeypatch):
    monkeypatch.setenv("TIMSIM_RUN_LOG", str(tmp_path / "runs.jsonl"))
    simulate("adult#001", days=1, seed=np.int64(3))
    assert json.loads((tmp_path / "runs.jsonl").read_text())["seed"] == "3"


def test_off_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("TIMSIM_RUN_LOG", "off")
    monkeypatch.setattr(runlog, "DEFAULT", tmp_path / "default.jsonl")
    simulate("adult#001", days=1, seed=3)
    assert not (tmp_path / "default.jsonl").exists()
