"""A machine-wide ledger of simulated subject-days.

Nothing recorded how much simulation had been run, so on 24 November 2026 a question about how many
days Boost had been tested against could be answered for real data and not for simulation. Every
`simulate()` call now appends one line to a JSON Lines file: when, the subject, the days requested and
simulated, the controller, the body, the seed, the script that ran it and the commit. The default file
is `~/.timsim/runs.jsonl`; `TIMSIM_RUN_LOG` names another, and `TIMSIM_RUN_LOG=off` turns it off, which
the test suite does so that its own runs are not counted.

Each record is written with one `os.write` on a file opened for appending, so lines from parallel
workers do not interleave. A failure to write gives a warning and the run carries on: the ledger is a
count, and losing a line must not cost a run.

Lines written before 26 December 2026 hold the subject's name as the controller for every controller
named after its subject (oref, Boost and `ReferenceAID`), so those can be attributed only through their
script, where it survives.

    python -m timsim.runlog     totals by script and controller
"""

import json
import os
import sys
import warnings
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

DEFAULT = Path.home() / ".timsim" / "runs.jsonl"


def path():
    v = os.environ.get("TIMSIM_RUN_LOG", "")
    if v.lower() == "off":
        return None
    return Path(v) if v else DEFAULT


@lru_cache(maxsize=1)
def _commit():
    from .provenance import _git

    return _git("rev-parse", "HEAD")


def _controller(result, driver):
    """The algorithm that ran. The bridge controllers take the subject's name as their own, so for them
    the label on the result says who and not what, and the class is logged in its place: the nearest one
    in `timsim.controller`, so that a producer's own subclass counts under the algorithm it wraps."""
    if driver is None or result.controller != result.name:
        return result.controller
    classes = type(driver).__mro__
    ours = (c for c in classes if c.__module__.startswith("timsim.controller."))
    return next(ours, classes[0]).__name__


def record(result, driver=None):
    p = path()
    if p is None:
        return
    simulated = len(result.minutes) * result.sample_time / 1440.0
    try:
        line = (
            json.dumps(
                {
                    "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "subject": result.name,
                    "days_requested": result.days_requested,
                    "days_simulated": round(simulated, 3),
                    "controller": _controller(result, driver),
                    "body": result.meta.get("body"),
                    "seed": result.meta.get("seed"),
                    # abspath raises when the working directory has been deleted
                    "script": os.path.abspath(sys.argv[0])
                    if sys.argv and sys.argv[0]
                    else None,
                    "commit": _commit(),
                },
                default=str,  # a numpy seed or day count must not fail a finished run
            )
            + "\n"
        )
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            os.write(fd, line.encode())
        finally:
            os.close(fd)
    except OSError as e:
        warnings.warn(f"run ledger not written to {p}: {e}", stacklevel=2)


def totals(p=None):
    """Runs and simulated subject-days, overall and by (script, controller)."""
    p = p or path() or DEFAULT
    by = defaultdict(lambda: [0, 0.0])
    if Path(p).exists():
        with open(p) as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except ValueError:  # a line cut short by a crash mid-write
                    continue
                k = (r.get("script"), r.get("controller"))
                by[k][0] += 1
                by[k][1] += r.get("days_simulated") or 0.0
    return sum(v[0] for v in by.values()), sum(v[1] for v in by.values()), dict(by)


if __name__ == "__main__":
    runs, days, by = totals()
    print(f"{runs} runs, {days:,.0f} simulated subject-days in {path() or DEFAULT}")
    for (script, ctl), (n, d) in sorted(by.items(), key=lambda kv: -kv[1][1]):
        print(f"  {d:12,.0f}  {n:7d} runs  {ctl}  {script}")
