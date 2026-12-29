# Scenarios

A scenario is one past event with its own flood extent, dates and districts. Boundaries, roads,
shelters and loss history are shared.

| Scenario | Districts | Flood extent | Losses |
| --- | ---: | --- | --- |
| `2025-nov-cyclone-ditwah` | 25 | UNOSAT, several satellites, 26 Nov to 2 Dec 2025, with landslide scars from Sentinel-2 | DMC situation report, 10 Dec 2025 |
| `2024-jun-sw-monsoon-floods` | 7 | UNOSAT, June 2024 | none open |
| `2017-sw-monsoon-kalu-ganga` | 8 | Netherlands Red Cross through HDX | DesInventar |
| `2016-may-kelani-floods` | 4 | you supply it | DesInventar |

```bash
just data-load-all                          # every scenario that can be downloaded
just data-load 2025-nov-cyclone-ditwah      # one scenario
just data-report                            # row counts, sources, what is inferred
```

Loading again is safe. Rows keep their ids, so saved plans stay valid.

## The 2016 floods

No open vector flood extent exists for May 2016, only map images, and Praxis does not trace images.
If you obtain a polygon file, for example by asking UNOSAT or the DMC, save it as
`backend/data/manual/kelani-2016-flood-extent.geojson` and run `just data-load 2016-may-kelani-floods`.
Until then `data-load-all` skips it. The event can still be replayed in the Risk outlook, which needs
rainfall only.

## Adding an event

1. Add a `ScenarioManifest` to `backend/app/etl/seed_manifest.py`: name, dates, districts, river points,
   and where the flood extent comes from (an HDX dataset, a direct download or a file you supply).
2. If DesInventar does not cover it, add an official per-district loss table under
   `backend/app/etl/reference` and point `outcome_report` at it.
3. Run `just data-load <slug>`, then `just data-report`.

Without a loss source the scenario still works, and Learn explains what is missing.
