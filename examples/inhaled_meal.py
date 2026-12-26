"""One meal covered by injected insulin, and by the same units inhaled, with no loop.

In a bench run of inhaled Technosphere insulin under a closed loop, reported on nightscout/Trio
pull request 1919, the arm in which the lung delivered 0.5 U to plasma per labelled unit showed
more low glucose after doses than the pump arm. This measures what the route alone does to the
glucose after a meal when the units reaching plasma are held equal and nothing doses in response.

Each adult eats 50 g of carbohydrate on its own basal rate, over ten minutes, since the model takes
a meal at 5 g per minute. The injected bolus is sized per subject, by bisection, so that glucose is
back at its pre-meal value 300 minutes later; that is a modelling choice standing in for a correct
carbohydrate ratio, since the population table's ratio is physiological and the titrated one
belongs to a loop. Two inhaled arms follow. One delivers the same units to plasma through the lung
compartment of Visentin et al. (Diabetes Technol Ther 2016;18(9):574-585), `ka` = 0.026 per minute.
The other rounds the bolus to a cartridge as the INHALE-3 conversion does (under 4 U to a 4 U
cartridge, 4 to under 6 to 8 U, 6 to under 8 to 12 U, 8 or more to 16 U) and delivers 0.5 U per
labelled unit, the figure of the bench arm in question; the lung of
`examples/inhaled_insulin_clamp.py` delivers 0.35. The table stops at 16 U, and the number of
subjects at each cartridge is recorded.

What is read is interstitial glucose without sensor error, as the change from the pre-meal value,
so the figures say nothing about a threshold: these subjects sit at their own basal glucose, which
is above the range a loop holds them in. No settings are read, so titration does not enter and the
subjects are taken in population order.

    python examples/inhaled_meal.py --subjects 40 --workers 7

"""
import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from simglucose.patient.t1dpatient import Action as PAction

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
MEASUREMENTS = os.path.join(REPO, "docs", "measurements")

from timsim import provenance
from timsim.patient import varying as V
from timsim.population import names

OUT = os.path.join(MEASUREMENTS, "inhaled_meal.json")

CHO_G = 50.0
WATCH_MIN = 300
KA_LUNG = 0.026                # Visentin 2016, per minute
PER_LABELLED_UNIT = 0.5        # units reaching plasma per labelled unit in the cartridge arm
BOLUS_CEILING_U = 40.0         # the bisection's upper bound
DROP_MGDL = 20.0               # a fall below the pre-meal value counted as a drop
SAMPLE_AT = (30, 60, 90, 120, 180, 240, 300)
ARMS = ("uncovered", "injected", "inhaled_same_units", "inhaled_cartridge")


def trace(name, injected_u=0.0, inhaled_u=0.0):
    """Glucose for `WATCH_MIN` minutes after the meal, with `inhaled_u` units reaching plasma."""
    p = V.from_population(name)
    q = p._params
    basal = q.u2ss * q.BW / 6000.0
    lung = inhaled_u * 6000.0 / q.BW                    # pmol/kg that will reach plasma
    g = [float(p.observation.Gsub)]
    for m in range(WATCH_MIN):
        first = m == 0
        p.step(PAction(CHO=CHO_G if first else 0.0, insulin=basal + (injected_u if first else 0.0)))
        if lung > 0.0:
            leaving = lung * (1.0 - np.exp(-KA_LUNG))
            lung -= leaving
            p.state[5] += leaving                       # plasma insulin, pmol/kg
            p._odesolver.set_initial_value(p.state, p._odesolver.t)
        g.append(float(p.observation.Gsub))
    return np.asarray(g, float)


def cartridge_label(bolus_u):
    return 4 if bolus_u < 4 else 8 if bolus_u < 6 else 12 if bolus_u < 8 else 16


def summarise(g):
    d = g - g[0]
    return {"change": {str(t): float(d[t]) for t in SAMPLE_AT},
            "lowest": float(d.min()), "lowest_min": int(np.argmin(d)),
            "highest": float(d.max()), "highest_min": int(np.argmax(d)),
            "lowest_to_90": float(d[:91].min()), "lowest_from_180": float(d[180:].min())}


def one_subject(name):
    lo, hi = 0.0, BOLUS_CEILING_U
    for _ in range(14):
        mid = (lo + hi) / 2.0
        g = trace(name, injected_u=mid)
        lo, hi = (mid, hi) if g[-1] > g[0] else (lo, mid)
    bolus = (lo + hi) / 2.0
    label = cartridge_label(bolus)
    return {"name": name, "bolus_u": bolus, "cartridge_label_u": label,
            "uncovered": summarise(trace(name)),
            "injected": summarise(trace(name, injected_u=bolus)),
            "inhaled_same_units": summarise(trace(name, inhaled_u=bolus)),
            "inhaled_cartridge": summarise(trace(name, inhaled_u=PER_LABELLED_UNIT * label))}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--subjects", type=int, default=40)
    ap.add_argument("--workers", type=int, default=7)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()

    subs = [n for n in names() if n.startswith("adult")][:a.subjects]
    print(f"{len(subs)} adults, {CHO_G:g} g, {WATCH_MIN} min, {a.workers} workers", flush=True)
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        rows = list(ex.map(one_subject, subs))

    if [r["name"] for r in rows] != subs or not rows:
        sys.exit("refusing to write: the rows returned are not the jobs requested")
    # A bolus at either end of the bisection was not found by it.
    if any(r["bolus_u"] < 0.01 or r["bolus_u"] > 0.99 * BOLUS_CEILING_U for r in rows):
        sys.exit("refusing to write: a bolus sat at a bound of the search")
    # The inhaled dose has to have reached plasma: an inhaled arm that agrees with the uncovered
    # meal received no insulin.
    if any(r["inhaled_same_units"]["change"] == r["uncovered"]["change"] for r in rows):
        sys.exit("refusing to write: an inhaled arm agrees with the uncovered meal")

    n = len(rows)
    bolus = np.asarray([r["bolus_u"] for r in rows])
    ratio = np.asarray([PER_LABELLED_UNIT * r["cartridge_label_u"] / r["bolus_u"] for r in rows])
    summary = {}
    for arm in ARMS:
        summary[arm] = {
            "change": {str(t): float(np.median([r[arm]["change"][str(t)] for r in rows]))
                       for t in SAMPLE_AT},
            **{key: float(np.median([r[arm][key] for r in rows]))
               for key in ("lowest", "lowest_min", "highest", "highest_min")},
            "dropped_to_90": int(sum(r[arm]["lowest_to_90"] <= -DROP_MGDL for r in rows)),
            "dropped_from_180": int(sum(r[arm]["lowest_from_180"] <= -DROP_MGDL for r in rows))}
    rec = {"provenance": provenance.stamp(), "n": n, "cho_g": CHO_G, "watch_min": WATCH_MIN,
           "ka_lung": KA_LUNG, "per_labelled_unit": PER_LABELLED_UNIT, "drop_mgdl": DROP_MGDL,
           "bolus_u": {"median": float(np.median(bolus)), "min": float(bolus.min()),
                       "max": float(bolus.max())},
           "cartridge_units_over_bolus_median": float(np.median(ratio)),
           "subjects_per_cartridge_u": {str(c): int(sum(r["cartridge_label_u"] == c for r in rows))
                                        for c in (4, 8, 12, 16)},
           "reference": {"lung": "Visentin et al., Diabetes Technol Ther 2016;18(9):574-585"},
           "summary": summary, "runs": rows}
    with open(a.out, "w") as fh:
        json.dump(rec, fh, indent=1)

    print(f"\ninjected bolus {np.median(bolus):.1f} U median ({bolus.min():.1f} to {bolus.max():.1f}); "
          f"the cartridge delivers {np.median(ratio):.2f} of it at the median")
    print("\nchange from the pre-meal value, mg/dL, median over subjects")
    print(f"{'arm':22}" + "".join(f"{t:>6}" for t in SAMPLE_AT)
          + f"{'lowest':>9}{'at':>5}   fell {DROP_MGDL:g}+ by 90 min, after 180 min, of {n}")
    for arm, s in summary.items():
        print(f"{arm:22}" + "".join(f"{s['change'][str(t)]:>6.0f}" for t in SAMPLE_AT)
              + f"{s['lowest']:>9.0f}{s['lowest_min']:>5.0f}"
              + f"   {s['dropped_to_90']:>3}, {s['dropped_from_180']:>3}")
    print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
