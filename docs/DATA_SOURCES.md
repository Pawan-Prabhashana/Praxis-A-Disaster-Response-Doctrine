# Praxis data sources

Every geospatial and tabular layer in Praxis is traced to a `data_source` row
(`name`, `url`, `license`, `fetched_at`, `notes`, `is_synthetic`). Real public
data and clearly-labelled sample data are never mixed without a flag. This
document is the human-readable ledger; `just data-report` is the live one.

## Scenarios shipped

Ingestion is parameterised by a **scenario registry** (`backend/app/etl/seed_manifest.py`),
keyed by slug; every pipeline reads its config from there. Two real historical
scenarios ship today, in different river basins, which is what proves the platform
is scenario-agnostic rather than a single hardwired replay. See `docs/SCENARIOS.md`
for the registry shape and how to add a third.

### 2017 South-West Monsoon Floods — Kalu Ganga basin
(`slug`: `2017-sw-monsoon-kalu-ganga`)

- **Where.** Ratnapura (LK91) and Kalutara (LK13), plus neighbouring Galle,
  Matara, and Colombo districts.
- **When.** Peak around 26 May 2017 (ingest window 14 May – 3 June 2017).
- **Why this event.** The brief asked for the most recent SW-monsoon flood with
  a *genuinely downloadable* geospatial flood extent, centred on the Kalu Ganga
  basin. The 2024 SW-monsoon UNOSAT product
  ([unosat-live-web-map-floods-in-sri-lanka](https://data.humdata.org/dataset/unosat-live-web-map-floods-in-sri-lanka))
  is a live web map, not a clean vector download. The May 2017 event has a
  satellite-derived flood-extent shapefile on HDX (Netherlands Red Cross
  Priority Index dataset) that loads reproducibly. That is why 2017 was chosen
  over 2024.

### 2016 May Floods — Kelani Ganga basin
(`slug`: `2016-may-kelani-floods`)

- **Where.** Colombo (LK11), Gampaha (LK12), Kegalle (LK92), and Kalutara (LK13)
  — the Kelani Ganga basin, a **different** river system than 2017's Kalu Ganga.
- **When.** Peak around 17 May 2016 (ingest window 14–25 May 2016), following
  Cyclonic Storm *Roanu*.
- **Why this event.** A second genuinely-real flood in a distinct basin: it has
  real DesInventar loss outcomes (so `/learn` stays real, unlike a recent event
  with no settled loss record), real GloFAS reanalysis + ERA5 rainfall for the
  Kelani, and a real UNOSAT/satellite flood extent. The extent is **not**
  programmatically fetchable as a clean vector (the 2016 HDX water-extents product
  is not a drop-in shapefile), so it loads via an **operator file-drop** — Praxis
  never fabricates it. See "Sample / inferred data" and `docs/SCENARIOS.md`.
- **Real-vs-synthetic ledger (2016).** Real: admin geography (shared COD-AB/PS),
  DesInventar incidents (2,283), GloFAS discharge (5 Kelani points), ERA5 rainfall,
  OSM shelters/roads (shared union layer), and the flood extent **once the file is
  dropped**. Synthetic/inferred: road closures derived from that extent (flagged),
  landslide placeholder (national, flagged). GloFAS 2016 is deterministic
  **reanalysis** — labelled as such, no forecast spread.

## Real sources (ingested automatically)

| Source | URL | License (as recorded) | Feeds | Notes |
| ------ | --- | --------------------- | ----- | ----- |
| **HDX COD-AB** (OCHA) | https://data.humdata.org/dataset/cod-ab-lka | CKAN `license_title` at fetch time (typically CC BY) | `admin_region` levels 0–4 | GN divisions (level 4) scoped to the seed districts. Reprojected to EPSG:4326. |
| **HDX COD-PS** (OCHA) | https://data.humdata.org/dataset/cod-ps-lka | CKAN `license_title` at fetch time | `admin_region.population`, `name_si`/`name_ta` | 2023 population joined by P-code onto levels 0–2. |
| **HDX / Netherlands Red Cross — Sri Lanka Floods May 2017** | https://data.humdata.org/dataset/priority-index-sri-lanka-floods-may-2017 | CKAN `license_title` at fetch time (CC BY) | `hazard_layer` (`flood_extent`) | `flood_srilanka_new` shapefile, clipped to the scenario bbox, dissolved and simplified. Real observed extent, not a model. |
| **OpenStreetMap** via Overpass | https://www.openstreetmap.org/ | ODbL 1.0 | `shelter` (candidates), `road_segment` | Schools / community centres / colleges are **candidate** shelters, not an official DMC registry. Major roads only (motorway–secondary). |
| **Open-Meteo Flood API (GloFAS)** | https://open-meteo.com/en/docs/flood-api | Open-Meteo CC BY 4.0; GloFAS / Copernicus EMS | `river_point`, `discharge_forecast` | Ensemble daily discharge (m³/s). For *historical* dates GloFAS is a deterministic reanalysis — we store whatever the API returns and **do not synthesise** a spread. |
| **Open-Meteo Archive (ERA5)** | https://open-meteo.com/en/docs | Open-Meteo CC BY 4.0; ERA5 / C3S | `weather_reading` | Daily precip, mean temperature, max wind for the event window. |
| **DesInventar Sri Lanka** | https://www.desinventar.net/DesInventar/profiletab.jsp?countrycode=lka (export `DI_export_lka.zip`) | DesInventar / UNDRR terms | `incident` (historical) | Flood/landslide/storm cards in the seed districts, used as the Phase-7 Learn baseline. |
| **GDACS** | https://www.gdacs.org/ | JRC / UN OCHA public alerts | `incident` (`scenario_id` null) | Live regional alerts. Zero alerts is a valid outcome — never fabricated. |

Raw downloads land in `backend/data/raw/` (git-ignored). Re-runs reuse the cache
unless `--force` is passed.

## Live current conditions (the one live surface)

`GET /api/v1/scenarios/{slug}/current-conditions` is the only endpoint that serves
genuinely **live** data. It fetches, on request, the **current** weather + a short
rainfall/discharge outlook for the scenario region and is **not stored**.

| Source | URL | Feeds | Notes |
| ------ | --- | ----- | ----- |
| **Open-Meteo Forecast API** | https://open-meteo.com/en/docs | `current-conditions` (temperature, precipitation, wind + short rainfall outlook) | Sampled at the scenario's primary weather point. |
| **Open-Meteo Flood API (GloFAS)** | https://open-meteo.com/en/docs/flood-api | `current-conditions` (short river-discharge outlook) | Sampled at the scenario's primary river point. |

Honesty rules for this surface (enforced in `app/services/conditions/live.py`):

- Marked **LIVE** with a `fetched_at` timestamp and the source; the payload carries
  a `disclaimer` stating it is regional context, **not** the historical event and
  **not** an official disaster alert.
- Cached briefly (~10 min) to avoid hammering the API.
- On a fetch failure it returns the **last-known** reading with `stale = true` and a
  reason — never a fabricated value. With nothing cached, the endpoint returns
  **503** rather than inventing numbers. The `/sense` panel additionally shows an
  **OFFLINE** flag when the browser is offline.

## Sample / inferred data (flagged `is_synthetic = true`)

| Layer | Why it exists | How it is labelled |
| ----- | ------------- | ------------------- |
| **Road closures** | No open real-time closure feed for Sri Lanka. Segments intersecting the *real* 2017 flood extent are marked likely impassable. | `data_source.key = synthetic-closures`, `is_synthetic = true` on every row. |
| **Landslide susceptibility** | NBRO zonation is the authoritative product but is **not openly downloadable** (formal request). If you place a file at `backend/data/raw/nbro_landslide.{geojson,gpkg,zip}`, it is loaded as real. Otherwise a distance-band **placeholder** is generated for Ratnapura. | Synthetic rows: `data_source.key = synthetic-landslide`, names prefixed `SYNTHETIC`, `is_synthetic = true`. |

> **Not synthetic — operator file-drop (2016 flood extent).** The 2016 Kelani flood
> extent is **real** but, as of a verified search on **2026-10-31**, **no open,
> downloadable inundation-extent VECTOR exists** for it, so it is loaded from a file
> you drop at `backend/data/manual/kelani-2016-flood-extent.geojson` (a polygon
> `.geojson`, or a zipped shapefile). What the public sources actually hold:
>
> - **Sentinel Asia** [2016 event page](https://sentinel-asia.org/EO/2016/article20160515LK.html)
>   — the authoritative emergency-observation record (ALOS-2, RADARSAT-2, Sentinel-1,
>   RISAT-1 from AIT/IWMI/JAXA), but the public products are **raster map images only**
>   (JPEG/PDF). The analysed vector value-added products went to Sri Lanka's DMC, not
>   to an open download. **We do not vectorise a map image.**
> - **World Bank waterdata** historical flood mapping — real ESA-DRM **vector** flood
>   maps, but only for 2003/2007/2008/2010/2014 — **no 2016 product**.
> - **HDX / UNOSAT portal** — 2017, 2024 and 2025 Sri Lanka flood extents exist as
>   vector; **no 2016 one** (the old `sri-lanka-water-extents-in-may-2016` dataset
>   404s and has no replacement).
>
> A genuine 2016 inundation vector must therefore be obtained via a **UNOSAT/DMC
> GIS-data request** and dropped in. Until the file is present, `hazard-flood` for
> 2016 **fails loudly** with the exact path to save — it is loaded as **real**
> (`is_synthetic = false`), never fabricated or hand-digitised. See `docs/SCENARIOS.md`.

Shelter **capacity** is never invented. Candidate OSM facilities keep
`is_synthetic = false` (the geometry is real OSM) and a property note that they
are not an official registry.

## Access caveats (not downloadable without a request)

- **NBRO** (https://www.nbro.gov.lk) — landslide hazard zonation. Loader accepts
  an operator-provided file; otherwise a flagged sample is used.
- **DMC** (Disaster Management Centre) — official incident / shelter / situation
  reports are not published as open geospatial layers. Praxis does not scrape
  or fabricate them. OSM candidates and DesInventar history stand in until an
  official feed exists.

## Engine split

The API uses the **async** SQLAlchemy engine (`asyncpg`). Ingestion uses a
**separate sync** engine (`psycopg`) so GeoPandas `to_postgis` and bulk loads
stay simple. Both URLs are derived from the single `PRAXIS_DATABASE_URL`. See
`docs/ARCHITECTURE.md`.
