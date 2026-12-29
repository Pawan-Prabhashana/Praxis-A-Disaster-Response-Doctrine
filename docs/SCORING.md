# Scoring

A plan is scored from 0 to 100 by a pure function (`backend/app/services/scoring/core.py`). The same
plan on the same scenario always gets the same score.

## Who is at risk

For each district:

```
at_risk = people inside the observed flood extent
        + people on landslide-prone slopes x modelled landslide probability for the event
```

People are counted on WorldPop's 100 m grid, scaled so that each district matches its official
population. The landslide probability is the chance of at least one landslide impact during the event,
from the [risk model](MODEL_CARD.md) run on the rain that fell.

## The four measures

| Measure | Weight | Formula |
| --- | ---: | --- |
| Coverage | 0.35 | people at risk in priority districts / all people at risk |
| Shelter | 0.30 | people sheltered in their own district / all who need shelter |
| Access | 0.15 | opened shelters still reachable / opened shelters |
| Resources | 0.20 | people served by teams and boats / all who need rescue |

```
score = 100 x coverage^0.35 x shelter^0.30 x access^0.15 x resources^0.20
```

Three choices matter:

- **Geometric mean.** The measures do not replace each other. Many shelters with nobody to run them
  are worth nothing, and a plan that helps no one scores 0.
- **Need is the whole scenario's.** Leaving a badly hit district out lowers the score. It can never
  raise it.
- **Supply is matched by district.** A bed in Colombo does not shelter someone in Kandy.

## Assumptions

| | Value |
| --- | ---: |
| People at risk who need shelter | 15% |
| People one team can support | 500 |
| People one boat can support | 200 |
| Beds: school, college, community centre, other | 500, 800, 200, 300 |
| A shelter is cut off if a closed road is within | 500 m |
| Early evacuation: shelter need, rescue need | x2, x0.5 |

These are planning values, not measurements. For Ditwah the 15% gives about 295,000 people needing
shelter, against 232,752 reported in shelters on 2 December 2025. The [stress test](UNCERTAINTY.md)
varies the ones that matter most.

## What the levers do

- **Priority districts** decide who is covered and where teams go.
- **Shelters** count only in their own district.
- **Teams and boats** go to districts by need, or in equal shares. Equal shares waste capacity where
  need is small.
- **Early evacuation** applies to priority districts whose people at risk reach the threshold.
- **Cut-off shelters** can stay closed, or be opened as a hedge in case the inferred closures are wrong.

## Labels

Each measure carries one label in the interface: **real**, **modelled** (rests partly on the risk
model), **inferred** (from the flood map, such as road closures) or **assumption**.
