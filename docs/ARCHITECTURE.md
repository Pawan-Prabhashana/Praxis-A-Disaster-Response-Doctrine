# Architecture

```mermaid
flowchart LR
  subgraph Public data
    A[UNOSAT, HDX, OSM<br/>DesInventar, DMC<br/>WorldPop, NASA, Copernicus]
    B[CHIRPS rain 1981-2025<br/>DesInventar 1990-2019]
    C[ECMWF ensemble<br/>current weather]
  end
  A -->|loaders| D[(PostGIS)]
  B -->|training| M[Risk model files<br/>in the repository]
  D --> F[FastAPI]
  M --> F
  C -->|on request, cached| F
  F --> W[React app]
```

## Backend

| Path | What it holds |
| --- | --- |
| `app/etl`, `app/ingest` | Download, clean and load public data. Run from the CLI, never by the API. |
| `app/ml` | Features, training, evaluation, the packaged data and the trained model. |
| `app/services/risk` | Live outlook, replay, similar storms. |
| `app/services/scoring` | The scorecard, its vectorised twin, the stress test and the plan search. |
| `app/services/brief` | Facts, template, language model, fact check, HTML and PDF. |
| `app/services/after_action` | Plans against recorded losses. |
| `app/api`, `app/schemas` | Routes and their request and response types. |

Choices worth knowing:

- **The scoring core is a pure function.** It takes resolved inputs and returns a result, with no
  database, clock or randomness. The stress test and the search run a NumPy version of the same
  formulas on thousands of plans at once, and a test compares the two.
- **The model ships with the code.** Training data and artefacts are under 2 MB, so the outlook runs
  without a data load, and CI can retrain and compare.
- **Loading keeps ids.** Loaders upsert on stable keys and remove only what disappeared, so a reload
  never breaks saved plans.
- **Two database drivers.** The API is async (asyncpg). Loaders use psycopg, because GeoPandas writes
  synchronously. Both URLs come from `PRAXIS_DATABASE_URL`.
- **Geospatial tools stay out of the API image.** They live in a separate `loader` image.
- **Outside services can fail.** The outlook falls back to the last one issued and says so. Current
  weather falls back to MET Norway. River and alert data are optional during a load.

## Frontend

React with one folder per feature in `src/features` (`risk`, `sense`, `decide`, `act`, `learn`). Server
data lives in TanStack Query, interface state in two small Zustand stores. Each page loads its own
code, so MapLibre and Recharts are fetched only when needed. `src/lib/api.ts` mirrors the backend types.

All text is in `src/config/locales`. TypeScript requires the Sinhala and Tamil files to have every key
of the English one, and a test checks that placeholders match.

The production build is an installable app. The shell works offline, and cached data is labelled as
cached.

## Main tables

| Table | Holds |
| --- | --- |
| `scenario`, `hazard_layer` | Events, flood extents, landslide layers |
| `admin_region` | Provinces, districts and divisions |
| `district_exposure` | People at risk per scenario and district |
| `district_outcome` | Recorded losses per scenario and district |
| `impact_record`, `incident` | The national loss history |
| `shelter`, `road_segment`, `road_closure` | Infrastructure and inferred closures |
| `river_point`, `discharge_forecast` | River discharge |
| `playbook`, `stress_run`, `brief`, `after_action` | What people create |
| `risk_snapshot` | The last live outlook, for when the weather provider is down |
| `data_source` | Name, licence and real or inferred status of every source |
