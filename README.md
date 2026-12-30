<p align="center">
  <img src="frontend/public/favicon.svg" width="112" alt="Praxis logo: two hands around Sri Lanka" />
</p>

<h1 align="center">Praxis</h1>

<p align="center">
  Flood and landslide risk, response planning and after-action review for Sri Lanka, built on open data.
</p>

<p align="center">
  <a href="https://praxis-a-disaster-response-doctrine.vercel.app"><b>Open the live demo</b></a>
</p>

<p align="center">
  <a href="https://github.com/Pawan-Prabhashana/Praxis-A-Disaster-Response-Doctrine/actions/workflows/ci.yml"><img src="https://github.com/Pawan-Prabhashana/Praxis-A-Disaster-Response-Doctrine/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT licence" />
</p>

![Risk outlook replaying Cyclone Ditwah](docs/images/risk-ditwah.png)

Praxis answers four questions a disaster officer faces, in order: which districts are at risk
this week, what plan fits the resources we have, how does that plan hold up when our assumptions
are wrong, and how did it compare with what actually happened.

It covers all 25 districts, works in English, Sinhala and Tamil, and installs as an offline-capable
app.

> **This is a research project, not a warning service.** For warnings follow the
> [Disaster Management Centre](https://www.dmc.gov.lk), the Department of Meteorology and NBRO.

## What it does

| | |
| --- | --- |
| **Risk outlook** | A seven-day flood and landslide probability for every district, from a model trained on 30 years of reported losses and run on all 51 members of the ECMWF ensemble. It shows why each district scores as it does and which past storms looked similar, and can replay any week from 2010 to 2025. |
| **Sense** | One map per event: satellite flood extent, observed landslides, candidate shelters, roads, river discharge and past incidents. |
| **Decide** | Build a plan with a live scorecard, stress-test it with Monte Carlo sampling, or let a genetic search (NSGA-II) find plans that hold up in bad cases within a budget. |
| **Act** | Export the plan as an operational brief in HTML or PDF. A language model can improve the wording, but every figure and district name it writes is checked against the computed facts. |
| **Learn** | Compare the plan with the losses recorded in each district. |

![The strategy search in Decide](docs/images/find-a-plan.png)

## How well it works

The model is tested the way it would be used: every two-year block from 2010 to 2019 is scored by a
model that saw only earlier years. The yardstick is the rule it has to beat, a three-day rainfall
threshold set for each district.

| 2010 to 2019, out of sample | Model | Rain rule | Difference (95% interval) |
| --- | ---: | ---: | --- |
| Landslide, average precision | **0.065** | 0.024 | +0.040 (0.023 to 0.065) |
| Flood, average precision | **0.148** | 0.114 | +0.035 (0.003 to 0.071) |
| Landslide impact days caught, alerting 3.7 days a year | **26%** | 10% | |
| Flood impact days caught, alerting 3.7 days a year | **20%** | 17% | |

**Cyclone Ditwah, November 2025**, came six years after the newest training label. Run on observed
rainfall, the model's four highest landslide districts (Nuwara Eliya, Kandy, Kegalle and Badulla)
held 73% of the 842 dead and missing. Ranking districts by the satellite flood map alone barely
relates to the recorded impact (rank correlation 0.18); adding landslide risk raises it to 0.75.

**Where it falls short**

- Most alerts are false alarms. Even at that strict budget, about one flood alert in four and one
  landslide alert in ten is followed by a serious impact.
- Measured by deaths alone, the simple rain rule does about as well (71% against 66% for landslides).
- On the May 2017 floods neither ranking matches the record (rank correlation -0.12 with or without
  landslide risk). One good event is not proof.
- These scores use measured rain. A live outlook also carries the forecast's own error.

The full evaluation, including how every threshold was chosen, is in the
[model card](docs/MODEL_CARD.md). `just ml-train` reproduces it in about a minute.

## Run it

You need [Docker](https://www.docker.com/), [uv](https://docs.astral.sh/uv/),
[Node.js](https://nodejs.org/) 20 or newer and [just](https://github.com/casey/just)
(`brew install uv node just`).
On macOS also run `brew install libomp`, which LightGBM needs.

```bash
git clone https://github.com/Pawan-Prabhashana/Praxis-A-Disaster-Response-Doctrine.git praxis
cd praxis
cp .env.example .env

just setup            # install dependencies
just db-up            # start PostGIS on port 5433
just migrate          # create the tables
just data-load-all    # download and load public data: about 450 MB, 5 to 15 minutes
just demo-seed        # two example plans per event
just dev              # http://localhost:5173
```

The API documentation is at http://localhost:8000/api/docs. No keys or accounts are needed. The Risk
outlook works as soon as the tables exist, because the model and its rainfall record ship with the
repository.

To run the production build in Docker, or host it free on Vercel and Neon, see [Deployment](docs/DEPLOYMENT.md).

## The data

| Used for | Source |
| --- | --- |
| Rainfall, 1981 to 2025 | [CHIRPS v2.0](https://www.chc.ucsb.edu/data/chirps), UC Santa Barbara |
| Rainfall forecast | ECMWF ensemble through [Open-Meteo](https://open-meteo.com/), MET Norway as fallback for current weather |
| Losses, 1990 to 2019 | [DesInventar Sri Lanka](https://www.desinventar.net/) |
| Losses, Cyclone Ditwah | Disaster Management Centre situation report, 10 December 2025 |
| Flood extents and landslide scars | [UNOSAT](https://unosat.org/) (2024, 2025), Netherlands Red Cross through HDX (2017) |
| People | [WorldPop](https://www.worldpop.org/) 100 m grid, scaled to official district totals |
| Terrain | Copernicus DEM GLO-90, NASA landslide susceptibility |
| Boundaries, roads, shelters, rivers | OCHA COD-AB and COD-PS, OpenStreetMap, GloFAS |

Every measure in the interface is labelled **real**, **modelled**, **inferred** or **assumption**.
Road closures are inferred from the flood map, and shelter capacities are planning assumptions,
because no open source records either. Licences and details are in [Data sources](docs/DATA_SOURCES.md).

## How it is built

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, PostGIS, LightGBM, NumPy. The scoring core is a pure
  function, and the stress test and search use a vectorised version that tests hold equal to it.
- **Frontend:** React 18, TypeScript, Vite, Tailwind, MapLibre GL, TanStack Query, Recharts.
- **Checks:** unit and PostGIS tests, a CI job that retrains the model and compares it with the
  published scores, and a smoke test of the full production stack.

| Document | |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | How the pieces fit and why |
| [Model card](docs/MODEL_CARD.md) | Data, method, evaluation and limits of the risk model |
| [Scoring](docs/SCORING.md) | The scorecard's formulas |
| [Uncertainty and search](docs/UNCERTAINTY.md) | The stress test and the plan search |
| [Brief](docs/BRIEF.md) | How generated text is kept to the facts |
| [After-action review](docs/AFTER_ACTION.md) | How plans are compared with recorded losses |
| [Scenarios](docs/SCENARIOS.md) | The events, and how to add one |
| [Deployment](docs/DEPLOYMENT.md) | Running it in production |
| [Demo script](docs/DEMO_SCRIPT.md) | A five-minute walkthrough |

Common commands: `just test`, `just test-integration`, `just lint`, `just data-report`. Run `just`
for the full list.

## Licence

Code: [MIT](LICENSE). The datasets keep their own licences.
