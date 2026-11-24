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


def record(result):
    p = path()
    if p is None:
        return
    simulated = len(result.minutes) * result.sample_time / 1440.0
    line = (
        json.dumps(
            {
                "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "subject": result.name,
                "days_requested": result.days_requested,
                "days_simulated": round(simulated, 3),
                "controller": result.controller,
                "body": result.meta.get("body"),
                "seed": result.meta.get("seed"),
                "script": os.path.abspath(sys.argv[0])
                if sys.argv and sys.argv[0]
                else None,
                "commit": _commit(),
            },
            default=str,  # a numpy seed or day count must not fail a finished run
        )
        + "\n"
    )
    try:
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
