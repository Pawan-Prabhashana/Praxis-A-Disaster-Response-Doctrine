# Uncertainty and the plan search

## Stress test

One score hides how fragile a plan is. The stress test re-scores a plan many times (500 by default)
while six inputs vary, each within a stated range:

| Input | Range (low, most likely, high) | Kind |
| --- | --- | --- |
| Share of people at risk who need shelter | 8%, 15%, 30% | assumption |
| Flood exposure | x0.6, 1.0, 1.5 | real uncertainty |
| Landslide risk | x0.5, 1.0, 1.6 | real uncertainty |
| Team and boat effectiveness | x0.6, 1.0, 1.2 | assumption |
| Shelter capacity | x0.7, 1.0, 1.3 | assumption |
| Road closure severity | x0.5, 1.0, 1.5 | from inferred data |

All are triangular distributions, and any can be switched off. The reason for each range is shown next
to it in the interface.

The results are the median, the 90% band, the chance of reaching a target score, and the **bad case**:
the 5th percentile. This is uncertainty in the inputs, not a measured spread of outcomes, and the
interface says so. The seed is stored with every run, so a run can be repeated exactly.

## Finding a plan

The search in Decide (`optimize.py`) looks for plans that do well in the bad case without wasting
resources. It uses NSGA-II, a genetic algorithm for two goals at once:

1. raise the bad-case score;
2. use a smaller share of the budget for teams, boats, shelters and districts.

It evaluates about 14,500 plans on 200 samples each in a few seconds, because scoring is vectorised
(`batch.py`, held equal to the reference scorer by tests). The finalists are then scored again on 2,000
fresh samples, so the reported robustness is not inflated by having been selected on.

The answer is a set of trade-offs, not one plan: how much to commit is the authority's decision. The
search only knows what the scorecard measures, so treat its plans as starting points.

On Cyclone Ditwah with the default budget, the "best value" plan scores 42 in the bad case using 56% of
the budget. The suggested default plan scores 33 using 77%.
