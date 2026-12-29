# Praxis Risk-Model Dataset — datasheet

The national, leak-safe, provenance-tracked training dataset for the Praxis Risk
Model (trained in Phase 12). This phase (11) **builds** the dataset; it trains
nothing. Read this before using the data — the known biases below are not
footnotes, they decide whether a model built on this is credible.

Build it with `just data-national` (resumable); inspect it with `just dataset-report`.

## Why this exists

Praxis's risk ranking has been a heuristic (areal flood exposure) that its own
after-action showed is **inverted** against real 2017 outcomes (Spearman −0.5:
Colombo ranked #1 at-risk with 0 deaths; Ratnapura ranked last with 84). Phase 12
trains a model on decades of real Sri Lankan loss records to fix that, evaluated
strictly out-of-time. The dataset's quality is therefore the whole ballgame.

## Leak-safety contract

The tables store **raw facts only** — dated loss records, daily weather, static
terrain. They contain **no time-aggregated features** (no historical
frequencies, base rates, or antecedent-rain indices) and **no feature derived
from outcomes or event-specific flood extents**. Phase 12 computes every such
feature itself, with an explicit training cutoff, so nothing here leaks future
information into a past prediction.

## Tables

### `impact_record` — the national hydromet loss record
One row per DesInventar card (national, all 25 districts, all years) whose event
normalises to a hydromet type. Raw dated facts; idempotent on the card UUID.

| Field | Meaning | Source field |
| --- | --- | --- |
| `event_type` | normalised: flood/flash_flood/urban_flood/heavy_rain/landslide/cyclone/storm | from `evento` |
| `event_type_raw` | verbatim DesInventar type | `evento` |
| `event_date` | day-precision | `fechano`/`fechames`/`fechadia` |
| `district_pcode` | COD-AB adm2 (via crosswalk) | `level1`/`name1` |
| `di_district_code`, `ds_code` | raw DesInventar codes | `level1`, `level2` |
| `ds_pcode` | COD-AB adm3 (point-in-polygon at load) | — |
| `deaths`/`missing`/`injured`/`affected`/`houses_destroyed`/`houses_damaged` | loss quantities | `muertos`/`desaparece`/`heridos`/`afectados`/`vivdest`/`vivafec` |
| `geom` | representative point (DS centroid or card coord) | — |

**NULL vs 0 is load-bearing.** A quantity is stored `NULL` when the card's
`hay_<x>` flag marks it *not recorded*, and kept as its value (including a real
`0`) otherwise. DesInventar misspells the missing-persons flag as
`hay_deasparece`; we read that exact name. Never treat NULL as 0.

### `district_daily_weather` — ERA5-Land daily precipitation
One row per (district, day): the **area-weighted** mean precipitation over
several ERA5-Land grid points inside the district (evenly-spaced interior lattice
at ~0.1°, so the arithmetic mean approximates the area mean). `grid_points`
records how many points were averaged. Coverage: 1974-01-01 → present.

### `district_static_features` — static terrain/exposure
One row per district; every field time-invariant (see Sources).

## Sources & licences

| Source | Used for | Licence | Notes |
| --- | --- | --- | --- |
| **DesInventar Sri Lanka** (national export `DI_export_lka.zip`) | `impact_record` | DesInventar/UNDRR terms | 130,140 cards; ~13.5k hydromet kept. |
| **COD-AB / COD-PS** (HDX, OCHA) | crosswalk, districts, population/area | CC BY (per HDX) | adm2/adm3 boundaries + 2023 population. |
| **ERA5-Land** via Open-Meteo historical archive | `district_daily_weather` | Open-Meteo CC BY 4.0; ERA5-Land / Copernicus C3S | ~0.1° (~9 km) reanalysis. |
| **Copernicus DEM GLO-90** (AWS Open Data, public, no key) | elevation, slope, slope>25° share | ESA/EU open | tiles N05-N10/E079-E082, mosaicked. |
| **NASA Global Landslide Susceptibility** (Stanley & Kirschbaum, 2017) | susceptibility mean + high-class share; the real landslide display layer | NASA open | ~1 km global model. |
| **COD-AB adm0 coastline** | distance to coast | CC BY (per HDX) | district centroid → national coastline. |

Open-Meteo politeness: the archive returns a point's full date range in **one**
call, so the whole history costs ~1 call per grid point (~150 total) — far under
the published free-tier limits (~10,000/day, 5,000/hour, 600/minute). The loader
caches each point to disk, is resumable, and honours a configurable daily cap
(`PRAXIS_OPENMETEO_DAILY_CAP`, default 9000), printing an ETA if it must resume.

GloFAS reanalysis daily discharge per district (task item B6) is **not** loaded
in this phase — it is optional and quota-sensitive; the per-scenario discharge
pipeline already covers the modelled events. It can be added later behind the
same resumable pattern.

## The crosswalk

DesInventar district/DS names → COD-AB P-codes, versioned in
`app/etl/crosswalk.py` (`CROSSWALK_VERSION`). The 25 DesInventar districts were
matched to COD's 25 by a spatial join of the export's bundled `ditric` layer —
**all 25 matched exactly one COD district, 0 unmatched**. The mapping is baked in
(not recomputed at load) so it is deterministic and reviewable. Spelling variants
are handled explicitly: e.g. DesInventar **"Moneragala"** vs COD **"Monaragala"**
(LK82), and **"Mulativu"/"Mullativu"** vs **"Mullaitivu"** (LK44). The "26 names"
sometimes reported for DesInventar is a spelling variant folded into the 25;
`just dataset-report` prints the live match rate, and unmatched cards are counted,
never silently dropped.

## Known biases (read this)

- **The 2005 reporting-regime change.** DesInventar reporting jumps sharply in the
  mid-2000s (~500 cards per 5 years in the 1990s → ~7,000 in 2005-2009). A naïve
  count of records or losses over time measures *reporting*, not *hazard*. Phase 12
  must normalise by era / use era-aware baselines. `dataset-report` breaks counts
  out by era so this is visible.
- **Spatial & urban reporting bias.** Densely-populated, urban, and accessible
  districts (e.g. Colombo) report more completely than remote ones. Low counts in
  a remote district may be under-reporting, not low hazard.
- **DesInventar ends in 2019.** There are effectively no usable records after 2019.
  Any event after that (e.g. the 2024 scenario) has **no recorded outcomes** —
  Praxis's Learn stage shows an explicit no-outcomes state rather than empty
  tables, and `has_desinventar_outcomes` gates the historical-incident load.
- **ERA5-Land resolution vs convective rain.** At ~9 km, ERA5-Land smooths intense,
  localised convective cells that drive flash floods. District means further
  average this. Treat daily precipitation as a regional signal, not a gauge.
- **Susceptibility-map resolution.** The NASA susceptibility model is ~1 km and
  global — a national screening layer, not local zonation. NBRO (higher resolution,
  request-only) is preferred where available and takes precedence in the loader.
- **Geolocation precision.** A card without its own coordinate is placed at its DS
  division's representative point; district-level cards with no DS fall back to NULL
  geometry. District-level analysis is sound; sub-district precision is not implied.
- **`affected`/`houses` completeness.** Many cards record deaths but leave other
  quantities unrecorded (NULL). Missingness per field is in `dataset-report`; do not
  impute silently.

## Reproduce

```bash
just db-up && just migrate && just data-load   # admin + a scenario (needed first)
# Operator drop-ins for static features (large; see the fail-loud messages):
#   backend/data/manual/copernicus_dem_glo90_lka.tif
#   backend/data/manual/nasa_landslide_susceptibility_lka.tif
just data-national      # impact_record, district_daily_weather, static features, real landslide
just dataset-report     # coverage, missingness, base rates, crosswalk match rate
```
