# Praxis — Adversarial Audit

*Read-only skeptical audit before a high-stakes competition. Findings verified by
running the stack and reading/probing the code, not by trusting the docs. Date of
audit: 2026-09-19.*

> **Update — integrity-fixes phase (2026-09-19).** The following were fixed and
> verified: **B1** (empty/near-zero-coverage plans now floor via a covered-need
> floor + a coverage gate at 40%; empty plan scores **0**, verified), **B2**
> (input caps 5000 teams / 2000 boats + documented plateau rationale), **T1** (the
> after-action now leads with a genuine per-strategy verdict — impact captured
> 100%/58%/28% across the three playbooks — and relabels the Spearman as
> scenario-level *model validation*, "identical for every playbook"), **T2** (guard
> tolerance tightened to 0.5% and the claim reworded everywhere to its true
> value-membership scope), **T3/M4-label** (2017 discharge relabelled "reanalysis
> (deterministic)"), **M6** ("Overview" → "Home"), **Br2** (documented that the
> at-risk multiplier cancels in the coverage ratio). The robustness reversal is
> **byte-identical** after the fixes (Wide 82.6/p05 62.9, Focused 71.6/p05 66.0).
> Remaining items (live conditions, second scenario, deeper guard context-binding)
> are later-phase work. Original findings below are preserved as the audit record.

> **Update — multi-scenario + live phase (Phase 10, 2026-09-20).** The two biggest
> credibility gaps are now **resolved**:
> - **M1 (nothing live) — RESOLVED.** A live current-conditions surface now exists:
>   `GET /api/v1/scenarios/{slug}/current-conditions` fetches **current** weather +
>   a short rainfall/GloFAS discharge outlook for the scenario region from
>   Open-Meteo, cached briefly, and the `/sense` context panel shows it behind a
>   **LIVE** badge with a fetched-at timestamp and source. It is explicitly labelled
>   regional context — *not* the historical event and *not* an official alert. On a
>   failed fetch or offline it degrades to the last-known reading with a **stale**/
>   **offline** flag; it never fabricates a value (503 when nothing can be served).
> - **M2 (one buildable scenario) — RESOLVED.** Ingestion is now parameterised: a
>   scenario **registry** (`etl/seed_manifest.py`) keyed by slug drives every
>   pipeline (no event constants inline). A genuine **second** historical scenario
>   ships — the **May 2016 Kelani Ganga floods** (Colombo/Gampaha/Kegalle/Kalutara),
>   a different basin than 2017 — with real admin geography, real DesInventar
>   outcomes (2,283 incidents), real GloFAS reanalysis + rainfall, and a real
>   satellite flood extent via operator file-drop (see docs/SCENARIOS.md). Both
>   scenarios coexist (per-scenario provenance keys; no cross-clobbering). Adding a
>   third is one registry entry. `just data-load-all` builds every scenario.
>
> **M4 (ensemble not consumed by the model)** is unchanged — the stress engine still
> parameterises uncertainty independently of the GloFAS ensemble; **M3/M5/M6** and
> the WEAK items stand. Cyclone **Ditwah** is deliberately **not** added: it has no
> validated downloadable flood extent, no settled post-event DesInventar loss record,
> and no live forecast ensemble ~10 months on — it is documented as the **live-event
> seam** (docs/SCENARIOS.md) rather than faked. The robustness reversal remains
> byte-identical (Wide 82.6/p05 62.9, Focused 71.6/p05 66.0); the full test/lint/
> build gate stays green (69 backend unit + 13 integration + 51 frontend).

---

## 1. Overall verdict

**Impressive and genuinely-built, but with two soundness holes that a hostile
judge can trigger in one click each, and a hard ceiling on real-world use because
it is a single historical replay.** The engineering is real: the scoring core is a
pure deterministic function of live PostGIS data, the Monte Carlo stress-test
genuinely samples and reproduces, provenance flags are wired through honestly, and
the whole test/lint/build gate is green and deterministic (59 backend unit + 13
integration + 47 frontend, twice, no flakiness). This is **not** a hardcoded shell.
But it is closer to a *beautiful retrospective analytics demo on one 2017 event*
than to *a tool a DMC officer could use in a live flood*. The flagship "inverted
alignment" insight is real about the **scenario** yet is presented as if it grades
the **chosen strategy** — and it is byte-identical for every playbook. The scoring
rewards a plan that protects nobody with 55/100. The "AI can't fabricate numbers"
claim overstates a shallow numeric-membership guard. And everything decision-useful
is retrospective: there is no live/current-conditions capability at all. It will
demo well if the script is followed; it will bruise under adversarial questioning.

---

## 2. Boot / build / test (verified)

| Step | Result |
| --- | --- |
| `just db-up` / `migrate` | ✅ healthy; alembic at head (0006). |
| Data present (persisted volume) | ✅ 14,410 real rows + 1,700 synthetic (`data-report`). `data-load` needs network but is idempotent/cached. |
| `just test-backend` ×2 | ✅ 59 passed, 0 flaky. |
| `just test-integration` ×2 | ✅ 13 passed, 0 flaky (~13s each). |
| `just test-frontend` ×2 | ✅ 47 passed, 0 flaky. |
| `just lint` | ✅ Ruff + Biome + tsc clean. |
| `just build` | ✅ clean; PWA `sw.js` generated. |
| `just demo-seed` ×2 | ✅ idempotent (one of each playbook; Wide 82.6 / Focused 71.6). |

No crashes, no non-determinism observed. The suite is solid.

---

## 3. Findings by severity

### [BROKEN] — soundness bugs a judge can trigger

**B1. A playbook that protects nobody scores 55/100.**
`backend/app/services/scoring/core.py:44` derives `people_needing_shelter =
displacement_rate × covered_at_risk`, where `covered` is the **priority set only**.
So an empty priority set → need = 0 → `shelter_adequacy` and `resource_adequacy`
both clamp to **1.0** (`core.py:65-68, 118-121`). Verified live: an empty-priority
playbook (0% coverage) scores **55.2** (coverage 0.0, shelter 1.0, access 0.35,
resource 1.0). Every playbook therefore has a ~50-point floor regardless of whom it
helps, and "do nothing" outscores many real plans.
*Fix idea:* base need on **total** at-risk (or the union of at-risk), so uncovered
population counts against shelter/resource adequacy; or gate the overall on
coverage.

**B2. Resource/shelter adequacy is trivially maxable and compresses the range.**
`resource_adequacy = (teams×500 + boats×200)/need`, clamped to 1 (`core.py:114-121`);
`teams` accepts up to 100000 (`schemas/playbook.py`). Verified: teams=100000 →
resource 1.0. Combined with B1, the scorecard's effective dynamic range is ~50-90,
so it *looks* more discriminating than it is.
*Fix idea:* diminishing returns / cap resources at a realistic multiple of need;
surface "over-provisioned" rather than rewarding it.

### [THEATER] — impressive-looking but hollow / overclaimed

**T1. The after-action "inverted alignment" is a scenario property sold as a
strategy verdict.** `after_action/analysis.py:157-163` computes Spearman between
`at_risk_population` (fixed per district, scenario-level) and `impact_score`
(scenario-level recorded). It does **not** depend on the playbook's levers.
Verified live across all three saved playbooks: **spearman = −0.5, label =
inverted, for every one of them**; only `blind_spots` differ. Yet `/learn` and the
docs frame it as "the strategy's Praxis at-risk ranking" and "did *this strategy*
predict impact." A judge who picks a different playbook sees the identical headline.
*Fix idea:* relabel honestly as "Praxis's at-risk **model** vs recorded impact"
(scenario-level), and make the genuinely playbook-specific parts (coverage of the
hardest-hit districts, blind spots) the headline.

**T2. "The AI cannot fabricate a number" overstates the guard.**
`brief/guard.py:75,91` builds the allow-set from **every number anywhere in the
facts JSON** and accepts any candidate within `max(0.5, 1%)` of *any* pool value.
Consequences: (a) a real number can be reused in a **false context** (e.g. "500
people died" passes because `team_capacity=500` is in the pool); (b) numbers within
1% of any source number pass (367,562 → "370,000" is 0.66% → passes); (c) only
numbers are checked — fabricated place names, causal claims, and qualitative
falsehoods pass untouched; (d) scale anchors {0,5,25,50,75,90,95,100} always pass.
It catches gross fabrication (999999) only.
*Fix idea:* bind numbers to their labelled field/context, tighten tolerance, and
frame the claim as "no number far from a source value," not "no fabrication."

**T3. "GloFAS ensemble" is a zero-width band for the 2017 replay.**
For historical dates GloFAS is a deterministic reanalysis, so the p25/p75/min/max
equal the mean (`etl/openmeteo.py:6-9` admits this). The `/sense` "GloFAS ensemble
discharge" layer therefore shows a single line dressed as an ensemble.
*Fix idea:* label it "reanalysis (deterministic)" for historical scenarios;
reserve "ensemble" for real forecast windows.

### [BRITTLE] — works only in narrow demo conditions

**Br1. The stress-test is real, but the *reversal narrative* needs the two demo
playbooks.** The Monte Carlo genuinely samples and works for an arbitrary third
playbook (verified: coherent output), but "wide loses to focused" only holds for the
seeded demo pair; `demo-seed` exists precisely to guarantee they're present with
seed 424242. Fine for the scripted demo, but the "reversal" is a property of those
two lever sets, not a general result.

**Br2. `at_risk` uncertainty cancels in the coverage metric.** In
`uncertainty.py:182-185` the at-risk multiplier is applied uniformly to all
regions, so it cancels in `population_coverage = covered/total` (the 0.35-weight
metric). The most heavily-weighted metric is unaffected by the "at-risk estimate"
uncertainty param, quietly narrowing what the stress test actually stresses.

### [MISSING] — expected by a real officer, absent

- **M1. Anything live.** *(RESOLVED in Phase 10 — see the update note at the top.)*
  No current weather/river levels, no real-time incident intake, no "as of now."
  Everything is a 2017 replay. A DMC officer in a live flood gets zero situational
  value. This is the single biggest gap vs. the pitch.
- **M2. A second scenario.** *(RESOLVED in Phase 10 — see the update note at the top.)*
  The ETL can only ever build the one hardcoded scenario (see §5). The scenario
  selector lists one row.
- **M3. Learn cannot evaluate a recent event.** After-action needs historical
  DesInventar outcomes; a 2025 event has none yet → `/learn` would be empty.
- **M4. The forecast ensemble is never consumed by the model.** Even where GloFAS
  returns a real ensemble, discharge feeds only the `/sense` chart — not
  `ScoringInputs`/the stress engine.
- **M5. No auth, no user, no decision audit trail** for an authority tool; anyone
  can create/delete playbooks.
- **M6. "Overview" nav → the marketing landing page** (`router.tsx` has no
  overview route; the item points at `/`), not an operational overview.

### [WEAK] — credible-but-soft assumptions

- **W1. Invented planning constants**, all flagged but domain-thin: shelter
  capacity (school 500 / college 800 / community 200 / default 300), displacement
  rate 0.15 flat, team 500 / boat 200 people, `models.py`. No citation; displacement
  rate isn't user-editable in the builder.
- **W2. Synthetic closures = "any road segment intersecting the flood polygon is
  impassable"** (`ingest/closures.py`) — crude; over-counts closures.
- **W3. Synthetic landslide susceptibility, Ratnapura only** (`ingest/landslide.py`)
  — a placeholder, honestly flagged, but it's the layer most relevant to the very
  insight the demo hinges on (landslide deaths).
- **W4. Uniform-density areal weighting** for at-risk population — stated, but a
  strong simplification.
- **W5. i18n string coupling:** `floodNote` hardcodes "2017 inundation" in en/si/ta
  — wrong for any other scenario.

### [FINE] — genuinely solid (sparingly)

- **F1. Scoring core** is pure, deterministic, lever-responsive, and computed from
  live PostGIS data (areal-weighted population ∩ flood). Not hardcoded.
- **F2. Monte Carlo stress-test** is real seeded sampling over documented
  distributions; reproducible; works for arbitrary playbooks.
- **F3. Provenance model** (real/synthetic/assumption) is wired through scoring →
  brief → after-action and is honest in most surfaces.
- **F4. Engineering hygiene:** green deterministic tests, clean lint/build, working
  prod Docker stack, PWA, enforced i18n structural parity.
- **F5. Epistemic-vs-aleatoric framing** in the stress test is correct and honest.

---

## 4. Competition kill-shot list (worst first)

1. **"Build a playbook that prioritises no districts — why does it score 55?"**
   *Exposure: HIGH.* Honest answer: need is derived from covered population, so an
   empty plan has "adequate" shelter/resources. It's a soundness bug (B1).
2. **"Switch playbooks — why is the after-action 'inverted alignment' the exact
   same −0.5?"** *Exposure: HIGH.* Honest answer: the alignment grades Praxis's
   scenario-level at-risk model, not the chosen strategy; the label overclaims (T1).
3. **"This is a 2017 replay. Show me a flood happening today."** *Exposure: HIGH.*
   Honest answer: there is no live capability; the platform is retrospective on one
   seeded event (M1).
4. **"Add Cyclone Ditwah / a second event, live."** *Exposure: HIGH.* Honest
   answer: ingestion is hardcoded to one scenario (§5); Learn can't work for a
   recent event (no DesInventar); a flood-extent polygon may not exist.
5. **"Your AI 'can't fabricate numbers' — watch."** Judge writes a sentence reusing
   a real pool number in a false claim. *Exposure: MEDIUM-HIGH.* It passes the guard
   (T2).
6. **"Your GloFAS ensemble has no spread."** *Exposure: MEDIUM.* Reanalysis is
   deterministic; "ensemble" is a misnomer here (T3).
7. **"Where do shelter capacities / closures / displacement rate come from?"**
   *Exposure: MEDIUM.* Invented planning constants; flagged but unsourced (W1-W4).

---

## 5. Practicality gap & scenario-agnosticism (most important)

### Runtime is scenario-agnostic; **ingestion is hard-wired to one scenario**

Good news: the **runtime** (scoring, stress, after-action, all API routes, the
entire frontend) is parameterised by `scenario_id`/`slug`. Grep of `frontend/src`
found **zero** hardcoded 2017/Kalu-Ganga/pcode coupling outside tests/locales.

Bad news: **everything upstream of the DB is singular.** Exact coupling sites:

- `backend/app/etl/seed_manifest.py` — the whole event as module constants:
  `SCENARIO_SLUG`, `SCENARIO_NAME`, `SCENARIO_EVENT_DATE`, `EVENT_START/END`
  (2017-05-14…06-03), priority + seed **district pcodes** (LK91/LK13/LK11/…),
  **6 Kalu Ganga river gauge points** with coordinates, **weather points**,
  description.
- `backend/app/ingest/scenario.py:59-75` — `get_scenario`/`require_scenario` resolve
  **the single** `SCENARIO_SLUG`; every ingest calls `require_scenario()`, so all
  pipelines can only ever populate that one scenario.
- `backend/app/ingest/hazard_flood.py:26` — `DATASET` is the specific HDX/NRC **2017
  flood-extent** dataset id; strings say "2017".
- `backend/app/ingest/desinventar.py:30` — fixed 5 `SEED_DISTRICT_NAMES`.
- `backend/app/ingest/closures.py` — closures derived from the 2017 flood extent.
- `backend/app/ingest/landslide.py:33` — Ratnapura-only (`LK91`) synthetic layer.
- `backend/app/ingest/flood.py` / `weather.py` — iterate the manifest's 2017
  river/weather points and date window.
- `frontend/src/config/locales/{en,si,ta}.ts` — `floodNote` hardcodes "2017".

### What adding **Cyclone Ditwah (Nov/Dec 2025)** would actually take

1. **Refactor the manifest into per-scenario config** (slug, dates, districts,
   river/weather points, flood dataset) and thread a scenario key through every
   `ingest/*` and `require_scenario`. *Moderate, mechanical, but touches all ETL.*
2. **A Ditwah flood/hazard extent polygon.** This is the **hard blocker**: at-risk
   population, closures, and the whole /sense/decide/act chain depend on a hazard
   polygon (population ∩ extent). For a 2025 cyclone you'd need a UNOSAT/Sentinel
   flood or wind-swath dataset that **may not exist as a ready feed** — and Ditwah
   hit different districts (Eastern/North-Central), so the seed district set is wrong.
3. **Learn will be empty for Ditwah.** DesInventar national loss data lags years;
   there are no 2025 records, so `recorded_outcomes` returns no data → the
   after-action degenerates. The predicted-vs-recorded design **cannot evaluate a
   recent event**, by construction.
4. **GloFAS forecast ensemble: not available now.** As of the audit date Ditwah is
   ~10 months past, so `fetch_discharge` returns **reanalysis (deterministic)**, not
   a forecast ensemble. A real ensemble only appears if ingested **during/before**
   the event window. And even then the stress-test wouldn't use it — discharge is
   not wired into `ScoringInputs` (M4). So "stress-test on measured forecast
   uncertainty" needs (a) real-time ingest window logic **and** (b) new wiring to
   feed the ensemble into the engine. Neither exists.

**Net:** the *cleanest* second scenario is **another historical flood with both a
UNOSAT extent and DesInventar outcomes** (so all four stages work). Ditwah is the
demo-sexy choice but blocked by hazard-extent availability, wrong district set, and
an unavoidably empty Learn stage.

### Live/current-conditions feasibility

**Low-moderate effort for the plumbing, but conceptually mismatched.** Open-Meteo's
forecast endpoints are already integrated (`fetch_weather` switches to the forecast
API for future dates; `fetch_discharge` can request forward ranges). A "current
conditions" strip (today's rainfall / river discharge for the scenario's points)
is a few hours of work. The catch: it's only meaningful for a **current** event/
region, and the app is architected around a fixed historical scenario — so the
value depends on first supporting a live scenario, not on the API call.

---

## 6. To win — prioritized (highest leverage first)

1. **Fix B1 (empty/low-coverage soundness).** Base shelter/resource need on total
   at-risk (or gate overall on coverage). Removes the #1 one-click kill-shot;
   ~an hour. Add a test asserting an empty playbook scores near 0.
2. **Fix T1 honesty.** Relabel the after-action as scenario-level model validation,
   and promote the genuinely playbook-specific parts (coverage of hardest-hit
   districts, blind spots) to the headline. Cheap, and defuses kill-shot #2.
3. **Add a live "current conditions" panel** (Open-Meteo forecast for the scenario
   region) with an honest "live" flag. Directly answers "is this usable now?" —
   highest credibility-per-effort.
4. **Parameterise the manifest and ship a genuine second scenario** — ideally
   another historical flood that has both a flood extent and DesInventar outcomes,
   so all four stages remain real. This kills the "one-trick replay" critique.
   (Document Ditwah's blockers honestly rather than faking it.)
5. **Strengthen or re-frame the brief guard** (context-bind numbers; tighten
   tolerance) so the "no fabrication" claim survives an expert probe.
6. **Source or soften the assumptions** (capacities, displacement, closures);
   make displacement rate user-editable; label the discharge "reanalysis" for
   historical scenarios.
