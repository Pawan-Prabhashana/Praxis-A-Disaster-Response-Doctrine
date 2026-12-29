# Scenarios — the multi-scenario model

Praxis is **not** a single hardwired replay. Ingestion is parameterised by a
**scenario registry**; every pipeline takes a scenario slug and reads its config
from one place. Two real historical scenarios ship today, in two different river
basins, and adding a third is one registry entry plus its real sources.

This document covers: the two shipped scenarios, the registry shape, how to add a
third, and the **Ditwah / live-event seam** — the honest boundary of what Praxis
will and won't fabricate.

## The two scenarios

| | 2017 (default) | 2016 |
| --- | --- | --- |
| **Slug** | `2017-sw-monsoon-kalu-ganga` | `2016-may-kelani-floods` |
| **Event** | SW-monsoon floods, peak 26 May 2017 | May floods (post-*Roanu*), peak 17 May 2016 |
| **Basin** | Kalu Ganga | **Kelani Ganga** (distinct river system) |
| **Districts** | Ratnapura, Kalutara, Galle, Matara, Colombo | Colombo, Gampaha, Kegalle, Kalutara |
| **Flood extent** | HDX shapefile (Netherlands Red Cross), fetched | UNOSAT/HDX, **operator file-drop** (see below) |
| **DesInventar** | Real (`desinventar-lka`) | Real (`desinventar-lka-2016`, 2,283 incidents) |
| **GloFAS** | Reanalysis (deterministic) | Reanalysis (deterministic) |

The two basins being different is the point: it demonstrates the pipelines are
scenario-agnostic, not tuned to one river. Both scenarios' data coexist in the
same database without clobbering each other (see "Provenance keys" below).

Build one scenario, or all of them:

```bash
just data-load                                   # default (2017)
just data-load scenario=2016-may-kelani-floods   # a specific scenario
just data-load-all                               # every registered scenario
just data-report                                 # honesty ledger (per source)
```

## The registry shape

The registry lives in `backend/app/etl/seed_manifest.py`: a dict `SCENARIOS`
keyed by slug, each value a frozen `ScenarioManifest`. Helpers:

- `get_manifest(slug=None)` — the manifest for a slug (or `DEFAULT_SLUG`); fails
  loudly on an unknown slug.
- `all_slugs()` — every slug, in registry order (drives `data-load-all` / `seed-all`).
- `all_district_pcodes()` — the union of all scenarios' districts, used to load
  admin geography and the OSM shelter/road layer **once** for the combined area.

A `ScenarioManifest` carries everything the ETL needs:

```python
ScenarioManifest(
    slug, name, hazard_type, status, event_date, description,
    district_pcodes,        # COD-AB adm2 P-codes scoping the scenario
    district_names,         # for filtering DesInventar loss records
    event_start, event_end, # discharge/weather window (rise → peak → recession)
    river_points,           # tuple[RiverPointDef]  — GloFAS sample points
    weather_points,         # tuple[WeatherPointDef] — rainfall/temp sample points
    flood_extent,           # FloodExtentSource (fetched HDX OR drop-in file)
    seed_source_key/name/url,
    desinventar_source_key, discharge_source_key, weather_source_key,  # see below
)
```

`FloodExtentSource` is either **fetched** (set `hdx_dataset` + `hdx_name_contains`
+ `hdx_shp_member`, as 2017 does) **or** an operator **drop-in** (set
`drop_filename`, optionally `drop_shp_member` for a zipped shapefile, as 2016
does). If neither yields a polygon, `hazard-flood` raises
`FloodExtentUnavailableError` with the exact source URL and save path — a flood
extent is **never** fabricated.

### Provenance keys (why scenarios don't clobber each other)

Point time-series are stored per-source and re-loading a scenario replaces rows
*by source id*. So each scenario gets **distinct** `discharge_source_key`,
`weather_source_key`, and `desinventar_source_key` (2017 keeps the original keys;
2016 uses `-2016`-suffixed keys). This is why loading 2016 doesn't delete 2017's
discharge/rainfall/incidents. Admin geography and the OSM shelter/road layer are
**shared** (loaded once for the union of districts), so they use single shared
source keys and a bbox-aware cache.

## Adding a third scenario

1. **Find a real event with real data in all four stages.** You need: COD-AB
   districts (already national), a downloadable/observed **flood extent**, GloFAS
   points on the affected river(s), rainfall points, and **settled DesInventar
   loss outcomes** (so `/learn` stays real — this is the hard constraint; a very
   recent event won't have them yet).
2. **Add one `ScenarioManifest` entry** to `SCENARIOS` with distinct provenance
   keys (suffix them so they never collide with an existing scenario).
3. **Provide the flood extent** — either a fetchable HDX dataset (`hdx_*` fields)
   or a drop-in file under `backend/data/manual/` (`drop_filename`).
4. `just data-load scenario=<your-slug>` then `just data-report` to verify the
   real/synthetic split. `all_district_pcodes()` will expand automatically, so the
   shared admin + OSM layers re-fetch to cover the new area on the next load.

No pipeline code changes — that's the whole point of the registry.

## The 2016 flood extent — exact file-drop

The 2016 Kelani extent is **real** but — verified on **2026-10-31** — **no open,
downloadable inundation-extent vector exists** for it, so it loads from a file you
provide. What a search of every candidate source actually found:

| Source | Reachable? | Has a 2016 Kelani **vector**? |
| --- | --- | --- |
| [Sentinel Asia — 2016 LK event](https://sentinel-asia.org/EO/2016/article20160515LK.html) | ✅ | ❌ raster map images only (JPEG/PDF; ALOS-2/RADARSAT-2/Sentinel-1/RISAT-1). Analysed vectors went to Sri Lanka's DMC, not an open download. |
| [World Bank waterdata — historical flood mapping](https://wbwaterdata.org/dataset/sri-lanka-historical-flood-mapping) | ✅ | ❌ ESA-DRM vectors for 2003/2007/2008/2010/2014 only — no 2016 |
| HDX / UNOSAT portal | ✅ | ❌ 2017, 2024, 2025 extents exist; no 2016 (old HDX dataset 404s) |
| HOT Export Tool | ✅ | ❌ live OSM — cannot reconstruct a historical 2016 inundation extent |

The hosts were all reachable — this is a **data-availability** gap, not a network
block. Praxis will **not** vectorise a raster map or hand-digitise an extent.

To complete the loop you need a genuine vector, obtained from:

1. A **UNOSAT / Sri Lanka DMC GIS-data request** for the May 2016 Kelani flood
   value-added product (shapefile/geodatabase), **or** any other authoritative
   satellite-derived **inundation polygon** for Colombo/Gampaha, May 2016.
2. Save the flood polygon as:
   `backend/data/manual/kelani-2016-flood-extent.geojson`
   (a polygon `.geojson`/`.json`, or a zipped shapefile — then set
   `drop_shp_member` on the manifest's `FloodExtentSource`). It must be **true
   vector polygon geometry** covering the Colombo/Gampaha area, reprojected to or
   readable as EPSG:4326 — not a PDF/raster/KMZ screenshot.
3. Re-run: `just data-load scenario=2016-may-kelani-floods`

Until the file is present, `hazard-flood` for 2016 fails loudly with this exact
path. The rest of the 2016 scenario (admin, DesInventar, discharge, rainfall,
shelters/roads) loads without it; only the flood extent and its derived road
closures wait for the drop.

## The Ditwah / live-event seam (worked example — deliberately NOT shipped)

A natural question is "why not add Cyclone **Ditwah**?" (or any current event).
Praxis deliberately does **not**, because doing it honestly is blocked on data
that does not yet exist — and faking any of it would violate the integrity model.
Documenting the seam is more valuable than a fabricated scenario.

**What a live/recent-event scenario would need, and where each piece plugs in:**

| Piece | Where it plugs into the registry / pipeline | Ditwah status (why it's blocked) |
| --- | --- | --- |
| Districts | `district_pcodes` / `district_names` (COD-AB is already national) | ✅ available |
| **Flood extent** | `FloodExtentSource` — fetched HDX **or** drop-in file → `hazard-flood` | ❌ no validated, downloadable vector extent yet |
| **Loss outcomes** | `desinventar_source_key` → `desinventar` → `/learn` | ❌ no settled DesInventar record for a just-happened event |
| Forecast ensemble | `river_points` → `flood` (GloFAS) | ❌ ~10 months on, no live forecast **ensemble** — only reanalysis |
| Rainfall | `weather_points` → `weather` | ✅ available (reanalysis/archive) |
| **Live conditions** | already generic — `current-conditions` works for **any** scenario's region | ✅ the live panel is not event-specific |

So the honest path is: the moment a validated flood extent (drop-in file) and a
settled loss record exist, a Ditwah scenario is **one registry entry** — no code
changes. Until then Praxis will not invent an extent, invent outcomes, or pass
reanalysis off as a live forecast. The live current-conditions panel (see
`docs/DATA_SOURCES.md`) already gives the "as of now" regional signal for any
scenario's area without pretending to be the event itself.
