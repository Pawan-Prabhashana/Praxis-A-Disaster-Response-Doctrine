# Judge Q&A — the hard questions

Crisp answers to the questions Praxis is most likely to be probed on. Deeper
detail is in [`SCORING.md`](SCORING.md), [`UNCERTAINTY.md`](UNCERTAINTY.md),
[`BRIEF.md`](BRIEF.md), [`AFTER_ACTION.md`](AFTER_ACTION.md), and
[`DATA_SOURCES.md`](DATA_SOURCES.md).

### How does the scoring work? Is it just made-up weights?

A playbook is scored by a **pure, deterministic** function on real data —
identical inputs always give an identical scorecard. Four metrics, explicit
documented weights (population coverage 0.35, shelter adequacy 0.30, resource
adequacy 0.20, accessibility 0.15). Each metric returns a 0–1 sub-score, the raw
numbers behind it, and a **provenance tag** (real / synthetic / assumption) shown
in the UI. At-risk population is real: district population ∩ the observed flood
polygon, areal-weighted. Nothing is hidden — the raw inputs and the flags are all
on screen. See `SCORING.md`.

### Epistemic vs. aleatoric uncertainty — why perturbation and not a GloFAS ensemble?

The 2017 event is **historical**. GloFAS reanalysis for a past event is a single
deterministic reconstruction — there is **no forecast ensemble** to sample. So we
do **not** fake meteorological spread. Instead we model **epistemic** uncertainty:
a seeded Monte Carlo over documented distributions of the *decision/environment
parameters* (displacement rate, at-risk estimate, resource effectiveness, shelter
capacity, road-closure severity). Every result is labeled "modeled (epistemic)
uncertainty, not measured forecast spread." The engine is built so that for a
future **live** event you'd swap the sampler for real GloFAS ensemble members with
no change to the aggregation — the seam exists, unimplemented. See
`UNCERTAINTY.md`.

### What is the robustness reversal, and is it real?

Yes, and it's reproducible (`just demo-seed`, fixed seed). *Wide coverage* wins the
deterministic score (82.6 vs 71.6) but *Focused & resourced* has a higher
worst-plausible floor (p05 ~66 vs ~63). Robustness is measured on the downside
(5th percentile) precisely because averages hide fragility. The tool detects and
headlines the reversal automatically.

### How do you stop the LLM from inventing numbers?

Structurally, not by hoping. The generator receives a typed **facts object** — the
only thing it may state as fact. After generation, a **numeric-consistency guard**
extracts every number from the AI text and checks it against the facts (tolerant
of formatting/rounding, strict on value). Any section containing a number that
isn't in the facts is **rejected and replaced by the deterministic template**. So a
number absent from Praxis's computed facts cannot ship. **Honest scope:** it is a
value-membership check — it guarantees no invented *number*, but it does **not**
verify a real number is used in the right context/unit, and it doesn't fact-check
non-numeric prose (full context-binding is future work). We word the claim to match.
The whole thing also works with **no API key** (pure template), and no test ever
calls a real LLM. The same guard
protects the after-action assessment. See `BRIEF.md`.

### What's real vs. synthetic, and why include synthetic at all?

Real: admin boundaries + population (COD-AB/PS), the 2017 flood extent (UNOSAT/NRC),
OSM shelters & roads, GloFAS discharge, DesInventar historical incidents. Synthetic
/ assumption: landslide susceptibility (placeholder until NBRO), road closures
(sample), shelter capacities (planning assumption — OSM records none), resource
posture (a user decision variable). We include them so the *product* is complete
and demonstrable, but each is **flagged in the UI and preserved through scoring,
the brief, and the after-action** — never presented as real. `data-report` /
`just data-report` prints the full real-vs-synthetic ledger.

### Show me something live — is any of this usable *right now*?

Yes. The `/sense` right panel has a **LIVE** current-conditions card:
`GET /api/v1/scenarios/{slug}/current-conditions` fetches, on request, the
**current** weather + a short rainfall/GloFAS discharge outlook for the scenario
**region** from Open-Meteo, with a fetched-at timestamp and source. We're careful
about what it claims: it's labelled *regional context* — **not** the historical
event being replayed and **not** an official disaster alert. It's cached briefly,
and on a failed fetch (or offline) it shows the **last-known** reading behind a
**stale/offline** flag rather than a fabricated one; with nothing to serve it
returns 503. It's the one genuinely live surface, and it's honest about being that.

### Isn't this just one scenario — a single 2017 replay?

Not anymore. Ingestion is driven by a **scenario registry**
(`etl/seed_manifest.py`); every pipeline takes a slug and reads its config from
there, with **no** event constants inline. Two real historical floods ship in
**different basins** — 2017 Kalu Ganga and **2016 Kelani Ganga** — the second with
its own real DesInventar outcomes (2,283 incidents), real GloFAS reanalysis +
rainfall, and a real satellite flood extent. They coexist without clobbering (per-
scenario provenance keys). `just data-load-all` builds every scenario; adding a
third is **one registry entry** plus its sources. See `docs/SCENARIOS.md`.

### Why not add Cyclone Ditwah (the recent event)?

Because doing it *honestly* is blocked on data that doesn't exist yet, and we won't
fake it. A real scenario needs all four stages real: a validated **flood extent**
(none downloadable for Ditwah yet), settled **loss outcomes** for `/learn` (no
finalised DesInventar record for a just-happened event), and — for a forecast — a
live **ensemble** (~10 months on there's only reanalysis, not a forecast spread).
So we document Ditwah as the **live-event seam**: exactly what data each piece
needs and where it plugs into the registry, so the day a validated extent + loss
record exist it's one entry, no code changes. The live current-conditions panel
already gives the "as of now" regional signal for any scenario. See
`docs/SCENARIOS.md`.

### The after-action says the plan "failed" — did you run it in 2017?

No, and the UI is explicit about this everywhere. The recorded side is the **actual
historical impact** (DesInventar), the historical response baseline — **not** the
outcome of executing a Praxis playbook. It's a *predicted-vs-recorded* benchmark:
did the strategy's at-risk ranking point where impact actually occurred? On the
seed data the answer is a striking **no** (inverted, Spearman −0.5), which is
exactly the kind of blind spot the Learn stage exists to surface.

### Is the after-action insight cherry-picked?

No — it falls out of the real data. Colombo, the most populous/flood-exposed
district, recorded **0 deaths** in 2017; Ratnapura, ranked last by flood exposure,
recorded the **most (84)**, as a landslide-prone hill district. The composite
impact (normalised deaths 0.5 / houses 0.3 / affected 0.2, raw components shown)
and the Spearman correlation are documented and deterministic. See `AFTER_ACTION.md`.

### Localization — did you machine-translate and hope?

The **core operational surface and every honesty/provenance/epistemic label** are
translated into Sinhala and Tamil, with self-hosted Noto fonts so both scripts
render offline. Anything not translated falls back to English per-key (never blank
or garbled). **Database content** (district names, source names) stays
English/romanized and is labeled as such — we don't fake-translate data.

### Does it work offline / on a bad network?

The app is an installable PWA. A service worker precaches the app shell, code, and
fonts, and serves API GETs network-first with a cache fallback, so a
previously-loaded dashboard survives a dropped connection. An honest **offline
indicator** and stale-data banner appear — cached data is never shown as live. The
one honest limitation: third-party CARTO basemap tiles aren't guaranteed
cacheable, so the map may render without tiles offline (the data still does).

### What's next?

Multi-scenario ingestion and a live current-conditions panel are **done** (the two
biggest audit gaps — see `docs/AUDIT.md`). Next: real **NBRO** landslide zonation
and **DMC** operational feeds (replacing the two synthetic layers); feeding the
GloFAS ensemble into the stress model for a live event (the sampler seam already
exists); a full **live-event scenario** once a validated extent + loss record land
(the Ditwah seam in `docs/SCENARIOS.md`); and calibrating the uncertainty
distributions against observed outcomes over multiple events.
