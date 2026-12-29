# After-action review

Learn compares a plan with the losses recorded in each district during the event. It does **not** show
what would have happened if the plan had been carried out.

## Recorded impact

Losses come from DesInventar for the 2017 floods and from the Disaster Management Centre's situation
report for Cyclone Ditwah, limited to the days of the event. Each district gets an impact score from 0
to 100:

```
impact = 0.5 x (dead + missing) + 0.3 x houses destroyed + 0.2 x people affected
```

Each part is first divided by the highest value of any district. A district with no record is shown as
"no recorded data", never as zero.

## What is reported

- **Impact covered.** The share of all recorded impact that fell in the plan's priority districts. This
  is the result for the plan.
- **Ranking check.** How well the risk estimate ordered the districts (Spearman rank correlation), once
  using the flood map alone and once with landslide risk. This tests the estimate, so it is the same
  for every plan on the event.
- **Districts hit but not prioritised**, and the largest miss, weighted by how badly it was hit.

## Results

| Event | Flood map alone | With landslide risk |
| --- | ---: | ---: |
| Cyclone Ditwah, 25 districts | 0.18 | **0.75** |
| May 2017 floods, 8 districts | -0.12 | -0.12 |

With the same resources, the example plan built on the flood map covers 30% of Ditwah's recorded impact
and the one that adds landslide risk covers 54%. For 2017 the figures are 62% and 59%, so landslide
risk did not help there.

The 2024 floods have no open district-level loss record, so Learn says that instead of showing zeros.
