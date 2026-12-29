# Model card: district flood and landslide risk

Version 2026.12. Code in `backend/app/ml`, trained files in `backend/app/ml/artifacts`.

## What it predicts

For each of Sri Lanka's 25 districts and each day, two probabilities: that a **flood** and that a
**landslide** causes a material impact on that day or the two days after it.

| Hazard | Counts as a material impact |
| --- | --- |
| Flood | a death, or 500 people affected, or 50 houses damaged |
| Landslide | a death, or 20 people affected, or 2 houses damaged |

It is meant to help rank districts for preparedness. It is **not** a warning system and it cannot say
which slope or street is in danger.

## Data

| | |
| --- | --- |
| Rain | CHIRPS v2.0, 0.25°, 1981 to 2025. Area mean and wettest cell per district and day. |
| Labels | DesInventar flood and landslide records, 1990 to 2019, summed by district and day. |
| Terrain | Copernicus DEM slope; share of land rated moderate or higher in NASA's landslide susceptibility map; distance to the coast. |
| People | Census population density. |

The packaged files are under 1 MB, so training needs no download. `just ml-build-data` rebuilds them
from the public sources.

## Method

- **Features.** Rain over 1 to 30 days, the same relative to the district's own 99th percentile
  (1981 to 2010), an antecedent wetness index, rain in neighbouring districts and across the island,
  season, and terrain. Every value for a day uses rain up to that day only.
- **Models.** LightGBM trees for floods. L2-regularised logistic regression for landslides, where only
  343 positive district-days exist in the ten test years and trees did no better.
- **Calibration.** Platt scaling fitted on out-of-fold scores.
- **Tiers.** Low, elevated, high and extreme are quantiles of the out-of-fold scores, set separately
  for each hazard. Landslides are rarer, so an extreme landslide day has a smaller probability than an
  extreme flood day.
- **Explanations.** TreeSHAP for the trees and exact contributions for the linear model, grouped into
  six drivers.
- **Live outlook.** Each of the 51 ECMWF members is scored in full. The interface shows the mean
  probability and the 5th to 95th percentile across members.
- **Similar storms.** Past days since 1990 whose district rainfall pattern is closest to the day shown.

## Evaluation

Rolling origin: each two-year block of 2010 to 2019 is scored by a model fitted only on earlier years,
91,300 district-days in all. Intervals resample whole months, because districts in one storm are not
independent.

| | Season average | Rain rule | Logistic | Trees |
| --- | ---: | ---: | ---: | ---: |
| Flood, average precision | 0.033 | 0.114 | 0.127 | **0.148** |
| Flood, ROC AUC | 0.732 | 0.863 | 0.881 | **0.888** |
| Landslide, average precision | 0.026 | 0.024 | **0.065** | 0.055 |
| Landslide, ROC AUC | 0.853 | 0.835 | **0.925** | 0.928 |

The method in use is in bold. By chance, average precision would be 0.011 for floods and 0.004 for
landslides.

If each district may alert on 1% of days (3.7 a year):

| | Flood model | Flood rain rule | Landslide model | Landslide rain rule |
| --- | ---: | ---: | ---: | ---: |
| Alerts followed by an impact | 23% | 19% | 10% | 4% |
| Impact days caught | 20% | 17% | 26% | 10% |
| Deaths on alerted days | 72% | 66% | 66% | 71% |

The gain is in fewer wasted alerts and more impact days caught. For deaths alone there is no clear
advantage, because the deadliest storms are also the wettest.

### Cyclone Ditwah, November 2025

The shipped model's newest label is from 2019, so Ditwah is unseen. Scored on **observed** satellite
rain, not a forecast:

| Highest landslide probability | | Dead and missing |
| --- | ---: | ---: |
| Nuwara Eliya | 54% | 126 |
| Kandy | 51% | 316 |
| Kegalle | 30% | 71 |
| Badulla | 29% | 101 |

These four held 73% of the 842 dead and missing. Across all 25 districts the rank correlation with the
toll is a more modest 0.42.

### Forecast rain against training rain

The model learns from CHIRPS but runs live on forecast-model rain. Over 2023 to 2025 the two agree on
annual totals (ratio 1.02) and on the 99th percentile of three-day rain (126 against 122 mm), and
rank district-days alike (correlation 0.95 for landslide risk, 0.82 for flood). No bias correction is
applied.

## Limits

- **Skill is measured on observed rain.** Live skill is lower and falls with lead time.
- **Most alerts are false alarms.** See the tables above.
- **Labels are reports, not truth.** Under-reported districts look safer than they are, and reporting
  changed over the years.
- **The highest landslide probabilities ran too high** in testing: 33 district-days averaging 26%
  were followed by an impact 9% of the time. Read them as "very high", not as exact odds. In the
  middle of the range the model ran too low.
- **Rain is averaged over about 25 km**, so a local cloudburst can be missed.
- **Two choices saw the test data.** The method for each hazard was picked on the same folds reported
  here. The susceptibility cut (moderate or higher, as NASA's own system uses) was compared with a
  stricter one on the 2017 and 2025 events, so the scenario results for those events are not fully
  independent.

## Reproduce

```bash
just ml-train                                                         # train and print the scores
cd backend && uv run --extra ml --extra etl python -m app.cli ml train --check   # fail if they differ
```

Training is deterministic. CI runs the second command on every push.
