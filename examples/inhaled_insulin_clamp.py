"""The time course of an inhaled insulin dose in S2008, measured by euglycaemic clamp.

A bench run of inhaled Technosphere insulin (Afrezza) under a closed loop, reported on
nightscout/Trio pull request 1919, found the simulated effect of a dose lasting well beyond the
end of effect a human clamp gives for it. This measures how long the simulated effect lasts and
which pathway carries the tail. It is the single-dose clamp of `examples/insulin_kinetics.py` with the dose
delivered through a lung compartment, run on the same subjects four ways: inhaled and
subcutaneous, each with the liver delay as published and with `ki` multiplied by 11.

The lung compartment is the one Visentin et al. identified on twelve adults with type 1 diabetes
(Diabetes Technol Ther 2016;18(9):574-585): the cartridge's insulin content enters the alveolar
space, leaves it at `ka` = 0.026 per minute, and a fraction `F` = 0.14 of what leaves appears in
plasma. A cartridge labelled 8 U contains 20 U. The subcutaneous arms are given `F` times the
content, so both routes deliver the same units to plasma and differ in timing alone.

The scale of 11 is the smallest at which the liver pathway reproduces the suppression timing of
Edgerton's clamp (`docs/PADOVA_AUDIT.md` entry 3, gate 1). It is used here as a diagnostic. The
audit found that no value of `ki` reproduces both that clamp and the meal response the parameter
was identified on, so the arm shows how much of the tail the pathway carries. It does not stand
for a corrected model.

Basal insulin runs throughout, so the infusion records the whole effect of the dose. The human
clamp this is read against (Grant et al., Clin Pharmacokinet 2022;61(3):413-422) was run without
basal insulin, and its infusion ends when the effect falls below the basal requirement.

No settings are read, so titration does not enter and the subjects are taken in population order.

    python examples/inhaled_insulin_clamp.py --subjects 40 --workers 7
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

OUT = os.path.join(MEASUREMENTS, "inhaled_insulin_clamp.json")

SETTLE_MIN = 240               # clamped at basal before the dose, so the start is a steady state
WATCH_MIN = 600                # ten hours after it, as in `insulin_kinetics.py`
CONTENT_U = 20.0               # the insulin in a cartridge labelled 8 U
F_LUNG = 0.14                  # Visentin 2016, fraction of the content reaching plasma
KA_LUNG = 0.026                # Visentin 2016, per minute
KI_SCALES = (1.0, 11.0)        # published, and the scale that meets the audit's clamp gate
REMAINING_AT = (60, 90, 120, 180, 240, 300)


def clamp_dose(job):
    """One subject, one route, one liver delay: the infusion holding the clamp after the dose."""
    name, route, ki_scale = job
    p = V.from_population(name)
    if ki_scale != 1.0:
        p.set_liver_delay(ki_scale)
    q = p._params
    basal = q.u2ss * q.BW / 6000.0                      # U/min
    target = float(q.Gb)
    integ, lung, baseline, gir = 0.0, 0.0, 0.0, []
    for m in range(SETTLE_MIN + WATCH_MIN):
        err = target - float(p.observation.Gsub)
        integ = float(np.clip(integ + 0.05 * err, -20.0, 60.0))
        rate = float(np.clip(0.5 * err + integ, 0.0, 60.0))
        dosing = m == SETTLE_MIN
        bolus = CONTENT_U * F_LUNG if (dosing and route == "subcutaneous") else 0.0
        if dosing and route == "inhaled":
            lung = CONTENT_U * 6000.0 / q.BW            # pmol/kg in the alveolar space
        p.step(PAction(CHO=0.0, insulin=basal + bolus))
        leaving = lung * (1.0 - np.exp(-KA_LUNG))
        lung -= leaving
        p.state[5] += F_LUNG * leaving                  # plasma insulin, pmol/kg
        p.state[3] += rate                              # mg/kg over one minute
        p._odesolver.set_initial_value(p.state, p._odesolver.t)
        if m >= SETTLE_MIN:
            gir.append(rate)
        elif m == SETTLE_MIN - 1:
            baseline = rate
    g = np.asarray(gir, float) - baseline
    total = float(g.sum())
    return {"name": name, "route": route, "ki_scale": ki_scale,
            "ki_per_min": float(q["ki"]), "gir_auc_10h": total,
            "gir_tmax_min": int(np.argmax(g)),
            "remaining": {str(t): float(g[t:].sum() / total) if total > 0 else float("nan")
                          for t in REMAINING_AT}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--subjects", type=int, default=40)
    ap.add_argument("--workers", type=int, default=7)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()

    subs = [n for n in names() if n.startswith("adult")][:a.subjects]
    jobs = [(n, route, k) for n in subs for route in ("inhaled", "subcutaneous")
            for k in KI_SCALES]
    print(f"{len(subs)} adults, {CONTENT_U:g} U content, {len(jobs)} clamps of {WATCH_MIN} min, "
          f"{a.workers} workers", flush=True)
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        rows = list(ex.map(clamp_dose, jobs))

    # Nothing is written unless the rows are the jobs that were asked for and every clamp
    # recorded an effect.
    if [(r["name"], r["route"], r["ki_scale"]) for r in rows] != jobs or not rows:
        sys.exit("refusing to write: the rows returned are not the jobs requested")
    if any(not r["gir_auc_10h"] > 0 for r in rows):
        sys.exit("refusing to write: a clamp recorded no effect above its baseline")

    def cell(route, k):
        return [r for r in rows if r["route"] == route and r["ki_scale"] == k]

    # The liver delay has to have reached the body: each row reports the `ki` it ran at, read
    # back from the patient, and the two scales must stand in the ratio that was asked for.
    for route in ("inhaled", "subcutaneous"):
        for x, y in zip(cell(route, KI_SCALES[0]), cell(route, KI_SCALES[1])):
            if abs(y["ki_per_min"] / x["ki_per_min"] - KI_SCALES[1] / KI_SCALES[0]) > 1e-9:
                sys.exit(f"refusing to write: {x['name']} did not run at the liver delay requested")

    summary = {}
    for route in ("inhaled", "subcutaneous"):
        for k in KI_SCALES:
            rs = cell(route, k)
            summary[f"{route}, ki x {k:g}"] = {
                "n": len(rs),
                "gir_auc_10h": float(np.median([r["gir_auc_10h"] for r in rs])),
                "gir_tmax_min": float(np.median([r["gir_tmax_min"] for r in rs])),
                "remaining": {str(t): float(np.median([r["remaining"][str(t)] for r in rs]))
                              for t in REMAINING_AT}}
    rec = {"provenance": provenance.stamp(), "n": len(subs), "content_u": CONTENT_U,
           "f_lung": F_LUNG, "ka_lung": KA_LUNG, "ki_scales": list(KI_SCALES),
           "settle_min": SETTLE_MIN, "watch_min": WATCH_MIN,
           "reference": {"lung": "Visentin et al., Diabetes Technol Ther 2016;18(9):574-585",
                         "clamp": "Grant et al., Clin Pharmacokinet 2022;61(3):413-422"},
           "summary": summary, "runs": rows}
    with open(a.out, "w") as fh:
        json.dump(rec, fh, indent=1)

    print("\nshare of the ten-hour effect still to come, per cent, median over subjects")
    print(f"{'arm':28}{'n':>4}{'AUC':>8}{'peak':>6}" + "".join(f"{t:>6}" for t in REMAINING_AT))
    for label, s in summary.items():
        print(f"{label:28}{s['n']:>4}{s['gir_auc_10h']:>8.0f}{s['gir_tmax_min']:>6.0f}"
              + "".join(f"{100 * s['remaining'][str(t)]:>6.0f}" for t in REMAINING_AT))
    print(f"\nwrote {a.out}")


if __name__ == "__main__":
    main()
