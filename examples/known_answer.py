"""Level 4, the known answer: does closing the loop move time in range by what DCLP3 measured?

Written 6 December 2026 to replace the 8 August figure (+12.9 points [8.2, 15.4] against +13.9),
which was measured on the hundred-subject population before the defence gain refit and the
reseeding, by switching a `loop` layer that no longer exists, and frozen as constants in
`timsim/validation/dclp3.py::KNOWN_ANSWER`. Nothing recomputed it. As that module says,
remeasuring means choosing a controller pair, so the choice is stated here and registered
before the run.

Design. The real side is the calibration half of the DCLP3 release (the sealed 40 per cent is
not opened), adults only, since the simulated panel is adult and 28 per cent of the closed-loop
calibration half is under 18 (issue 52), and readings from after randomisation only, since the
Clarity export also carries the run-in, when the closed-loop arm was not yet on closed loop. It
uses the Clarity export because the sensor-augmented pumps did not record the glucose they were
shown, so the pump-received source covers one arm only. Time in range per participant, 70 to
180 mg/dL inclusive, the definition the bench's producers use (`dclp3.arm_outcomes`, behind
the frozen real figures, used below 180).

The simulated side is the forty titrated adults of `examples/panel.py`, 28 days on the bench
seed, every shipped layer on, under two drivers: the Control-IQ stand-in, because DCLP3's
closed-loop arm ran Control-IQ, and open-loop basal-bolus therapy as the stand-in for the
sensor-augmented pump. Both arms see the same person, the same meals, the same announcement and
the same site failures.

Registered before the run.

Statistic. The trial is between subjects, so the comparison is made on the same footing: the
difference of arm medians on each side, each with a bootstrap that resamples each arm
separately, and the verdict on the bootstrap distribution of the simulated difference minus the
real one. The paired median difference on the simulated side, which is the more favourable
design, is reported beside it and not used for the verdict.

Sign. Closed loop above open loop on both sides.

Size. Larger on the simulated side than the trial's. `meal_yield_ranking.json` put the trend
loop well above open-loop therapy on twenty subjects, and the open-loop arm here boluses only
for meals the person announces, under the shipped default in which some are not, while a real
pump user also corrects by hand.

Verdict. Reproduced if the 95 per cent interval of the simulated minus the real difference
covers zero; otherwise not reproduced, with the size and direction of the miss. The real arm of
about twenty adult pump participants dominates that interval, so only an excess of roughly ten
points or more can be told from agreement.

Completion. The comparison is on the subjects completing both arms. An open-loop run ending
early on hyperglycaemia removes one of the largest differences, so excluding it biases the
simulated difference towards zero, against the registered direction; terminations are counted
by arm and direction. The run refuses to write when fewer than 30 subjects complete both arms,
when any run raised, or when the two arms agree on every subject.

Result, 6 December 2026 (commit 6c225ac, `docs/measurements/known_answer.json`). The real side
reads 79.4 against 62.3 per cent, +17.1 points [+8.6, +26.7], on 36 closed-loop and 20 pump
adults. Thirty-five of the forty simulated subjects completed both arms: the stand-in reads 82.2
and open-loop therapy 60.8, +21.4 [+16.7, +25.3] as a difference of medians and +21.1 [+19.4,
+25.2] paired. Simulated minus real is +4.3 [-6.6, +13.7], which covers zero, so the effect is
reproduced by the registered rule. The sign is as registered and the simulated effect is the
larger, as registered, by less than this design can resolve. Five runs ended early: four
open-loop runs on hyperglycaemia and one of each arm on hypoglycaemia, and the four bias the
simulated difference towards zero.

    python examples/known_answer.py
"""
import argparse
import json
import multiprocessing as mp
import os
import sys
from collections import Counter

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from timsim import provenance, seeds

OUT = os.path.join(REPO, "docs", "measurements", "known_answer.json")
WORKERS = 7
ARMS = ("control-iq", "basal-bolus")
MIN_COMPLETING = 30
BOOT = 2000


def tir(g):
    g = np.asarray(g, float)
    return float(100.0 * np.mean((g >= 70) & (g <= 180)))


def job(args):
    name, driver, days = args
    from timsim.simulation.run import DEFAULT_LAYERS, simulate
    from timsim.therapy import titrate
    try:
        prof = titrate.profile_for(name)
        r = simulate(name, days=days, seed=seeds.BENCH, layers=DEFAULT_LAYERS,
                     controller=driver, profile=prof)
    except Exception as e:  # noqa: BLE001  any failure is recorded and refused in main
        return name, driver, {"name": name, "arm": driver, "completed": False,
                              "error": f"{type(e).__name__}: {e}"[:200]}
    return name, driver, {"name": name, "arm": driver, "completed": bool(r.completed),
                          "termination": r.termination, "tir": tir(r.cgm), "days": days}


def median_difference(a, b, seed):
    """Difference of medians and a bootstrap that resamples each group separately."""
    rng = np.random.default_rng(seed)
    bs = np.array([np.median(rng.choice(a, len(a))) - np.median(rng.choice(b, len(b)))
                   for _ in range(BOOT)])
    return float(np.median(a) - np.median(b)), bs


def real_side():
    import pandas as pd
    from scipy import stats
    from timsim.validation import dclp3
    if not os.path.exists(dclp3.cache_path("clarity")):
        dclp3.build_cache(source="clarity")
    s = dclp3.split()
    if s["fingerprint"] != dclp3.SPLIT_FINGERPRINT:
        raise SystemExit("the sealed DCLP3 split has changed; nothing written")
    r = dclp3.roster()
    rand = pd.read_csv(dclp3._path("PtRoster_a.txt"), sep="|", encoding="utf-16")
    rand = dict(zip(rand.PtID, pd.to_datetime(rand.RandDt).astype("datetime64[s]").astype(np.int64)))
    out = {}
    for arm in (dclp3.CLOSED_LOOP, dclp3.PUMP):
        adults = {p for p, age in dclp3.ages_by_participant(arm).items() if age >= 18}
        ids = set(r.loc[r.trtGroup == arm, "PtID"]) & set(s["calibration"]) & adults
        vals = []
        for p, segs in dclp3.traces(participants=ids, source="clarity").items():
            t = np.concatenate([seg[0] for seg in segs])
            g = np.concatenate([seg[1] for seg in segs])
            after = t >= rand[p]
            if after.sum() * 5.0 / 1440.0 >= 7.0:   # the same week's minimum traces() applies
                vals.append(tir(g[after]))
        out[arm] = np.array(vals)
    clc, sap = out[dclp3.CLOSED_LOOP], out[dclp3.PUMP]
    diff, bs = median_difference(clc, sap, seed=0)
    return {"source": "clarity", "split_fingerprint": s["fingerprint"],
            "filter": "calibration half, age 18 and over, after randomisation, 7 days minimum",
            "closed_loop": {"n": len(clc), "median": float(np.median(clc))},
            "pump": {"n": len(sap), "median": float(np.median(sap))},
            "difference": diff, "ci95": [float(np.percentile(bs, 2.5)),
                                         float(np.percentile(bs, 97.5))],
            "mann_whitney_p": float(stats.mannwhitneyu(clc, sap).pvalue)}, bs


def main():
    from examples.panel import dosable
    from timsim.analysis.cohort import paired_subjects
    from timsim.analysis.signatures import boot_ci
    ap = argparse.ArgumentParser()
    ap.add_argument("--subjects", type=int, default=40)
    ap.add_argument("--days", type=int, default=28)
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--min-completing", type=int, default=MIN_COMPLETING)
    a = ap.parse_args()

    real, real_bs = real_side()
    print(f"DCLP3 calibration-half adults after randomisation: closed loop "
          f"{real['closed_loop']['median']:.1f} (n {real['closed_loop']['n']}) against pump "
          f"{real['pump']['median']:.1f} (n {real['pump']['n']}), {real['difference']:+.1f} "
          f"[{real['ci95'][0]:+.1f}, {real['ci95'][1]:+.1f}]", flush=True)

    subs = dosable(a.subjects)
    jobs = [(n, d, a.days) for n in subs for d in ARMS]
    with mp.Pool(a.workers) as pool:
        got = {(n, d): o for n, d, o in pool.imap_unordered(job, jobs)}

    raised = [o for o in got.values() if "error" in o]
    if raised:
        raise SystemExit(f"{len(raised)} run(s) raised, nothing written: {raised[:3]}")
    both, _ = paired_subjects(list(got.values()), key=lambda r: r["arm"])
    if len(both) < a.min_completing:
        raise SystemExit(f"only {len(both)} of {len(subs)} subjects completed both arms, "
                         f"below {a.min_completing}; nothing written")
    loop = np.array([got[(n, ARMS[0])]["tir"] for n in both])
    open_ = np.array([got[(n, ARMS[1])]["tir"] for n in both])
    if np.array_equal(loop, open_):
        raise SystemExit("the two arms agree on every subject, so the driver never reached "
                         "the runs; nothing written")

    diff, sim_bs = median_difference(loop, open_, seed=1)
    gap = sim_bs - real_bs
    gap_ci = [float(np.percentile(gap, 2.5)), float(np.percentile(gap, 97.5))]
    paired = boot_ci(loop - open_)
    sim = {"subjects": len(subs), "completing_both": len(both),
           "arm_median_tir": {ARMS[0]: float(np.median(loop)), ARMS[1]: float(np.median(open_))},
           "difference": diff, "ci95": [float(np.percentile(sim_bs, 2.5)),
                                        float(np.percentile(sim_bs, 97.5))],
           "paired_median": float(paired[0]), "paired_ci95": [float(paired[1]), float(paired[2])],
           "terminations": {d: dict(Counter((got[(n, d)]["termination"] or {}).get("direction")
                                            for n in subs if not got[(n, d)]["completed"]))
                            for d in ARMS}}
    verdict = {"simulated_minus_real": float(diff - real["difference"]),
               "simulated_minus_real_ci95": gap_ci,
               "reproduced": bool(gap_ci[0] <= 0.0 <= gap_ci[1])}
    print(f"TimSim, {len(both)} of {len(subs)} completing both: {diff:+.1f} "
          f"[{sim['ci95'][0]:+.1f}, {sim['ci95'][1]:+.1f}], paired {paired[0]:+.1f} "
          f"[{paired[1]:+.1f}, {paired[2]:+.1f}]; arms {sim['arm_median_tir']}")
    print(f"simulated minus real {verdict['simulated_minus_real']:+.1f} "
          f"[{gap_ci[0]:+.1f}, {gap_ci[1]:+.1f}]: "
          f"{'reproduced' if verdict['reproduced'] else 'not reproduced'}")
    with open(OUT, "w") as fh:
        json.dump({"provenance": provenance.stamp(), "days": a.days, "seed": seeds.BENCH,
                   "min_completing": a.min_completing,
                   "arms": list(ARMS), "real": real, "simulated": sim, "verdict": verdict,
                   "per_run": [{"subject": n, "driver": d, **o} for (n, d), o in sorted(got.items())]},
                  fh, indent=1)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
