# TimSim

A person-in-the-loop layer over the UVA/Padova virtual patient, with a generated population of
screened subjects in place of the usual 30: 100 by default, and 600 for the measurements in
`docs/`.

## Why

A physiological simulator describes a body. Compare its output against real continuous
glucose data and most of the differences that survive turn out to have nothing to do with
the body.

We measured that, in July 2026, before this package existed. Eleven statistics that
distinguish a real glucose trace from a simulated one were computed the same way on
simglucose's thirty published subjects and on 192 real closed-loop users of four open-source
systems. Six of the eleven were matched by no class of published subject, one of them the drift
in sensitivity from week to week, which is zero by construction. A reconstruction of the two
central refinements of the licensed S2013 model, insulin sensitivity that varies through the day
and from day to day and a defence of glucose production during lows, matched none of the eleven
for adults. Those reports came from the fidelity suite this package grew out of, which is kept in a
private repository. Part of the reason is that simglucose implements S2008, which has no counterregulation at all, so a subject
going low there is defended by carbohydrate or by nothing. A hepatic defence of glucose
production is added here, fitted on a stepped hyperinsulinaemic clamp reproduced in silico across
300 adults: undefended, the median production at a 55 mg/dL plateau is 0.46 mg/kg/min, with 86 of
230 adults producing none, and the gain shipped is 0.05
(`docs/measurements/hypo_defence_gain.json`, 6 September 2026). The gaps that remain are
unaffected by changes to the differential equations, because they are not properties of the
equations:

- people eat without telling the algorithm, so real traces carry a fat tail of sharp rises
  that a simulator with announced meals cannot produce
- people eat carbohydrate when they go low, so real hypoglycaemia recovers in about an
  hour rather than nearly two, and overshoots
- the sensor is noisier than the model says, and produces compression lows that the model
  has no mechanism for
- the algorithm's own sensitivity setting drifts week to week
- every real cohort is running an automated loop, correcting continuously, so the
  simulator has to be driven by one to be comparable at all

This package adds those as layers, each of which can be switched on and off independently,
along with a fifth the comparison turned up later: infusion sets that stop absorbing and get
noticed hours afterwards, which is where most real time above 180 mg/dL comes from.

How well that works is judged two ways. A classifier given 24-hour
windows of this simulator and of the DCLP3 trial's closed-loop participants, holding out
whole subjects, separates them at an area under the curve of 0.770, where published subjects
with no layers score 0.946, a four-layer version without the site layer scores 0.835, and the
null's 95th percentile is 0.511 (`docs/arbiter_*.json`, 25 August 2026). On the ten marginal
statistics of the capability panel, with every layer on, four fall inside the real range
(`docs/measurements/capability_table.json`, 24 August 2026). The default is the arm the
classifier finds hardest to tell from real data. The counts of five and six of eleven in
[docs/FIDELITY.md](docs/FIDELITY.md) were measured at the earlier defence gain of 0.20, and that
document carries the argument.

## What it does not do

It will not reproduce a specific person's counterfactual trajectory under a dosing change.
The statistic that decides this is the spread of where glucose ends up thirty minutes after
a stuck high, which is where varying insulin efficacy shows up and which is the quantity a
dosing decision bets on. On the current capability panel that spread is 22.75 mg/dL (10th to 90th
percentile across 76 runs, 17.9 to 28.2) against a real 26.5 to 33.5, below the real range (`docs/measurements/capability_table.json`, 24 August
2026). An earlier figure of 27.0, inside the range, was measured on ten subjects before the
population was regenerated and has not survived. Treat this as a stress-test simulator, not a
stand-in for a trial.

The generated subjects are a resampling of a published cohort of thirty. They inherit whatever
that cohort fails to represent, and they carry no independent information about human
variability. What they add is resolution, so that a comparison is less at the mercy of one
awkward subject.

Two different quantities have both been called the carbohydrate response here, and they point
opposite ways. Read off the settings, the model credits a gram with less than the trial does,
because a virtual subject's correction factor is measured from its own physiology and comes out
below the 40.0 mg/dL per unit DCLP3 participants ran. Measured
as an excursion, by giving a subject one meal on basal alone and running it again eating
nothing, the model rises a median 21.5 mg/dL per 10 g at 50 g across 306 subjects
(`docs/measurements/meal_response.json`, 25 August 2026) against 15.7 to 19.7 per logged 10 g across real
uncovered meals, and logged grams under-state intake.

So the model's settings credit a gram with less than a real person's settings do, and its body
does more with a gram than a real body appears to. The first is a statement about the settings
and bounds what an algorithm dosing off them will do; the second is a statement about the
physiology and bounds what an unannounced meal costs. `docs/PADOVA_LIMITS.md` carries both with
the code that measures them.

## Install

```
pip install simglucose
pip install -e .
python -m timsim.population.build --n 100
python -m timsim.population.hovorka --n 100      # the second body, optional
```

The population is generated on your own machine rather than shipped with the package, so
nothing derived from the published parameter tables is redistributed here. Generation
takes about 25 minutes on an Apple M4 Pro and is deterministic given the seed.

To reproduce a published figure rather than just run the package, install
`requirements-lock.txt` first. It pins the environment every number in `docs/` was measured
in, including simglucose itself, which is the physiological model and not an incidental
dependency.

The validation suite also wants a copy of the DCLP3 trial data, which is public but not
redistributed here. `docs/VALIDATION.md` covers where to get it and what to set `DCLP3_DIR`
to.

## Use

```python
from timsim import simulate, signatures

r = simulate("adult#001", days=28)
print(r.summary())
# Rounded to one decimal:
# {'name': 'adult#001', 'days': 28, 'completed': True, 'mean': 148.9, 'cv': 32.3,
#  'tir': 75.2, 'tbr': 1.5, 'tar': 23.3, 'insulin_per_day': 59.9, 'rescues': 25,
#  'unannounced_meals': 60, 'isf_weekly_cv': 9.9}
```

A cohort, and how well it matches real data:

```python
from timsim import simulate_cohort, signatures
from timsim.population import names

results = simulate_cohort(names("adult"), days=28)
print(signatures.report(signatures.evaluate(results)))
```

One layer at a time, which is how any claim about a mechanism should be made:

```python
for layers in [(), ("physiology",), ("physiology", "behaviour"),
               ("physiology", "behaviour", "sensor"),
               ("physiology", "behaviour", "sensor", "site")]:
    r = simulate("adult#001", days=28, layers=layers)
    print(layers, round(r.cv, 1), round(r.time_below_70, 1))

# and the controller is a separate axis, not a layer
open_loop = simulate("adult#001", days=28, controller="basal-bolus")
```

Your own algorithm, driven through simglucose's controller interface, with the behaviour
layer still supplying unannounced meals and rescue carbohydrate around it:

```python
from simglucose.controller.base import Controller, Action

class MyController(Controller):
    def policy(self, observation, reward, done, **info):
        return Action(basal=0.02, bolus=0.0)

results = simulate_cohort(days=28, controller_factory=lambda name: MyController(None))
```

Judging that algorithm on safety rather than on time in range, with the criteria fixed
before the run:

```python
from timsim.validation import faults, gate

print(gate.fingerprint(design=gate.design_of(results)))   # record this first
print(gate.report(gate.evaluate(results)))
```

`examples/safety_gate.py` runs the whole sequence: register the criteria, measure the
noise floor, inject the fault scenarios, then run the cohort that produces the verdict.
[docs/EVIDENCE.md](docs/EVIDENCE.md) explains what has to be true for that verdict to mean
anything, and [docs/OSAID.md](docs/OSAID.md) covers what an adapter for one of the
open-source systems still needs.

[docs/MODEL.md](docs/MODEL.md) describes the UVA/Padova simulator underneath, taken from the
equations as implemented rather than from the papers, since most of the arguments in the
other documents turn on what that model does and does not contain.
[docs/SIMULATOR.md](docs/SIMULATOR.md) describes what this package puts on top of it, and
[docs/CAPABILITY.md](docs/CAPABILITY.md) states what the result can and cannot be used for,
against the licensed S2013 and S2017 releases and against 101 real users.

The studies live in the Research-Papers repository under `TimSim/`, one file each, written so
that a piece of work can be read on its own: the question, how it was measured, what came out,
and what it means. [docs/papers/](docs/papers/) indexes them. Most are negative, which is not an
accident of presentation. More mechanisms and explanations were refused than adopted, and the
ones that survived did so after two or three candidates had been eliminated by measurement.

## The person, the rig, and the controller

These are three different things and the package keeps them apart. An earlier version did
not, and listed a correction algorithm among the properties of a body.

The person is the layers, each of which switches off independently so that a difference
between two runs is attributable to a named mechanism:

| Layer | Mechanism | What it moves |
|---|---|---|
| `physiology` | insulin sensitivity varying by time of day and day to day | glucose variability, diurnal amplitude |
| `behaviour` | meals announced imperfectly, lows treated with carbohydrate, an adapting sensitivity setting | rise tail, hypoglycaemia recovery, sensitivity drift |
| `sensor` | measurement jitter and compression lows, on the reading everything acts on | the two sensor statistics |
| `site` | infusion sets whose absorption fails and gets noticed late | time above 180, and how long a high lasts |

The rig is how an algorithm reaches that person: a monitor reporting every five minutes,
and a pump with the delivery ceilings in `timsim/therapy/limits.py`. It is always present,
because there is no other way to touch a body. Without the ceilings the bench is
unphysical, and they bind in practice: the reference algorithm has been observed asking
for a 35 U bolus, which the pump clamped to 11.

The controller is whatever is driving, and it is not part of the person.
`controller="reference"` is the built-in correction loop and the default,
`controller="basal-bolus"` is open-loop therapy, and anything with simglucose's
`policy(observation, reward, done, **info)` is the algorithm under test.

One thing that follows is worth knowing before quoting any figure here. The fidelity
numbers compare this person plus the reference controller against real people plus
Control-IQ. That is the right comparison, since a real person cannot be observed without
their algorithm either, but it validates the pair. Bringing your own algorithm replaces
half of what was validated.

Each layer is a small module. `timsim/person/behaviour.py` does most of the work and runs
to about 200 lines.

The sensor layer sits inside the loop rather than being applied to the finished trace, so
a compression low reaches the algorithm and the simulated person while the underlying blood
glucose in `Result.bg` stays untouched. Everything an algorithm asks for then passes
through the delivery ceilings in `timsim/therapy/limits.py`, and every clamp is counted.

## The population

`timsim/population/derive.py` records something worth knowing about the published
parameter tables. Of their 62 columns, only 29 are free. The rest are either constant
across all thirty subjects, or determined exactly by the model's own balance equations at
the basal steady state. Those relations are written out in that module and checked against
all thirty published subjects to twelve significant figures. That is what makes generating
a new subject tractable: sample the free parameters, close the rest, then screen.

Candidates are drawn from the joint distribution of the published subjects of their own
class, in a space where the parameters are roughly Gaussian, with the covariance shrunk
towards its diagonal because ten subjects cannot support a 29-dimensional covariance.
Carbohydrate ratio and correction factor are not sampled at all. They are measured from
each subject's own model, the way a clinician titrates.

A candidate is then rejected for any of the following: diverging on basal alone, failing
to hold its fasting glucose, leaving the 40 to 500 mg/dL band when given three meals with
matched boluses, needing an implausible daily insulin dose, or ending up with measured
settings outside the human range. The acceptance rate and a breakdown of the refusals go
to `params/vpop_report.json`.

## A second body

Every comparison above is made on one set of equations, so an ordering that belongs to S2008
rather than to the algorithms cannot be seen on its own. `timsim/patient/hovorka.py` supplies a
second body, the model of Hovorka et al. (2004) with the virtual population of Resalat et al.
(2019), behind the same interface. A subject named `hovorka#NNN` runs on it, and the person,
sensor, site and controller layers are unchanged, so the equations are the only thing that
differs between `simulate("adult#001")` and `simulate("hovorka#001")`. The activity layer and the
S2008 liver options are refused for a Hovorka subject rather than ignored.

Its settings are titrated the same way and kept in a store of their own
(`python examples/titrate_cohort.py --cohort hovorka --subjects 100`), and the ranking runs on
it with `python examples/rank_drivers.py --prefix 'hovorka#'`. Two rankings are compared only
when they ran on the same simulation and driver code, which `tests/test_body_comparison.py`
checks.

Ranked on both bodies at the same code, 40 titrated subjects over 28 days, one of 18 paired
comparisons (six pairs of drivers on three outcomes) reverses by the registered definition, in
which both intervals exclude zero on opposite sides, and the point estimates agree in sign on 15.
oref0 SMB gives the most time in range on both, and the Control-IQ stand-in the most time below
70 mg/dL. The reversing pair, oref0 SMB against the trend loop on the low blood glucose index,
reverses at the edge of what either design resolves. Sizes
are not shared: differences in time below 70 mg/dL involving the stand-in are larger on Hovorka,
mostly because S2008 raises glucose production as glucose falls and Hovorka does not, and the two
bodies bracket that unmeasured slope from opposite sides. A hypoglycaemia difference in points is
therefore quoted with the body it was measured on.

The second body is not a better one. An uncovered meal rises 33.0 mg/dL per 10 g on it against
15.7 to 19.7 in real data, and settings clearing the consensus hypoglycaemia limits were found for
68 of its 100 subjects. Both bodies lack counterregulation, so agreement between them bounds a
result to that shared assumption. [docs/HOVORKA.md](docs/HOVORKA.md) carries the checks against
the published population, the registered rankings and the decomposition of the difference in size.

## Relationship to simglucose

This sits on top of simglucose rather than forking it. simglucose supplies the
differential equations, the sensor and pump models, and the environment loop, and its
interfaces are used unchanged, so a controller written for simglucose runs here without
modification. The published parameter tables are read from your simglucose install and are
not redistributed. The Hovorka body is this package's own code and does not use simglucose's
equations; its population is generated locally from the sampling procedure of Resalat et al.,
whose repository carries no licence and is not redistributed either.

## Is it any good?

[docs/ISSUES.md](docs/ISSUES.md) logs every defect found in this package and in the work
built on it, in the order it was found, with how it surfaced and what was done. Defects
introduced while investigating are logged there the same way as ones that were already
present.

There are seven graded levels of check in [docs/VALIDATION.md](docs/VALIDATION.md), running
from whether the code does what it claims through to how large a difference it can
actually resolve. Two of them carry most of the weight for a comparison.

Running the same controller twice on forty subjects over 28 days gives +0.86 percentage points
of time in range [-2.49 to +1.90], so the null comes out null, and the same design resolves 2.8
points (`docs/measurements/driver_ranking.json`, 6 September 2026). A projection from an earlier
twenty-subject design gave a narrower figure, so the floor is read at the size it was measured
at.

Closing the loop, with the Control-IQ stand-in against open-loop therapy on the 35 of forty
titrated adults completing both arms over 28 days, moves time in range by +21.4 points [+16.7, +25.3]. The DCLP3 trial randomised that
comparison in 168 people over 26 weeks, and on the adults of its calibration half, after
randomisation, the difference is +17.1 points [+8.6, +26.7]. Simulated minus real is +4.3
[-6.6, +13.7], so the effect is reproduced, by a design that could not tell an excess smaller than
about ten points from agreement (`docs/measurements/known_answer.json`, 6 December 2026).

The graded structure has already paid for itself. It caught two defects that no amount of
distributional comparison would have found. Subjects were being dosed on somebody else's
settings, because ratios had been drawn from the published cohort rather than measured
from each subject's own model. And every run opened with a zero-insulin step that kicked
each subject off its steady state. Fixing both improved the fidelity table by three
statistics.

## Can it say an algorithm is safe?

Not on its own, and the reason is exposure rather than fidelity. A hundred subjects over
28 days is 2800 subject-days, and seeing no severe events across all of it bounds the
underlying rate no lower than about one per 2.6 subject-years. A system whose true rate is
one per five subject-years would show nothing.

What it can support is a pre-clinical gate: criteria fixed in advance, a cohort run
against them, and a verdict quoted with the exposure that produced it. That is the claim
the UVA/Padova simulator was accepted for in 2008, ahead of a trial rather than instead of
one.

Whether the gate means anything turns on whether the bench orders algorithms correctly,
which is checked against algorithms broken on purpose rather than against real systems
whose true ordering nobody knows. `timsim/controller/reference.py` supplies a plain
algorithm and four named defects, and `timsim/validation/ranking.py` requires the safety
score to rise at every step as one defect is dialled from none to severe.
[docs/EVIDENCE.md](docs/EVIDENCE.md) sets out all six mechanisms and what each one is still
missing.

## Reading a result

Statistics come with a bootstrap interval and a verdict against the real range. A point
estimate on its own is not a finding. Where output from this package is used to argue for
a change in treatment, the counterfactual caveat above needs stating alongside it: the
simulator ranks options, and a within-person trial decides.
[docs/READING_A_RESULT.md](docs/READING_A_RESULT.md) states which comparisons the bench
supports, at what resolution, and which it does not, with the size of each measured residual.

## Licence

MIT. simglucose has its own licence; this package depends on it and does not vendor it.
