import json

import numpy as np
import pytest
from simglucose.controller.base import Action

from timsim import runlog
from timsim.controller.oref import OrefController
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
    monkeypatch.chdir(tmp_path)
    simulate("adult#001", days=1, seed=3)
    assert not list(tmp_path.iterdir())


class NoInsulin:
    name = "adult#001"  # the bridge controllers are named after their subject

    def policy(self, observation, reward, done, **info):
        return Action(basal=0.0, bolus=0.0)


def test_a_controller_named_after_its_subject_is_logged_by_class(tmp_path, monkeypatch):
    log = tmp_path / "runs.jsonl"
    monkeypatch.setenv("TIMSIM_RUN_LOG", str(log))
    simulate("adult#001", days=1, seed=3, controller=NoInsulin())
    assert json.loads(log.read_text())["controller"] == "NoInsulin"


def test_a_subclass_counts_under_the_algorithm_it_wraps():
    class Local(OrefController):
        pass

    result = type("R", (), {"name": "adult#001", "controller": "adult#001"})
    assert runlog._controller(result, Local.__new__(Local)) == "OrefController"


def test_a_failed_write_warns_and_the_run_is_kept(tmp_path, monkeypatch):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("TIMSIM_RUN_LOG", str(tmp_path / "file" / "runs.jsonl"))
    with pytest.warns(UserWarning, match="run ledger not written"):
        assert simulate("adult#001", days=1, seed=3).completed


def test_a_record_that_cannot_be_built_warns_and_the_run_is_kept(tmp_path, monkeypatch):
    def deleted(_):
        raise FileNotFoundError("the working directory has been deleted")

    monkeypatch.setenv("TIMSIM_RUN_LOG", str(tmp_path / "runs.jsonl"))
    monkeypatch.setattr(runlog.os.path, "abspath", deleted)
    result = type("R", (), {"name": "a", "controller": "trend", "minutes": [0], "sample_time": 5,
                            "days_requested": 1, "meta": {}})
    with pytest.warns(UserWarning, match="run ledger not written"):
        runlog.record(result)
