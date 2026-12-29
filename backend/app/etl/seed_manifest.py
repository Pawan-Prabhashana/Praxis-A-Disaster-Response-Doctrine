"""Scenario registry: the real events Praxis ships with.

Each scenario is one ``ScenarioManifest`` in ``SCENARIOS``. Pipelines take a slug
and read their configuration from here, so no event constants live in pipeline
modules. Geodata is downloaded on demand into the git-ignored cache.

  * 2017 South-West Monsoon floods and landslides (Kalu Ganga basin)
  * 2016 May floods (Kelani Ganga basin; needs an operator-supplied extent)
  * 2024 June South-West Monsoon floods
  * 2025 Cyclone Ditwah (island-wide)

Adding another is one more entry here plus its real sources (docs/SCENARIOS.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

# The DesInventar Sri Lanka export effectively ends in 2019. A later event needs a
# situation report for its outcomes; without one, Learn says so.
DESINVENTAR_COVERAGE_END_YEAR = 2019


@dataclass(frozen=True)
class RiverPointDef:
    """A river location to fetch GloFAS discharge for."""

    key: str
    name: str
    river_name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class WeatherPointDef:
    """A location for the live current-conditions panel."""

    key: str
    name: str
    lat: float
    lon: float


@dataclass(frozen=True)
class FloodExtentSource:
    """Where a scenario's real satellite flood extent comes from.

    Either ``hdx_dataset`` (fetched from HDX like 2017) OR a drop-in file the
    operator places under ``backend/data/manual/`` (for events without a
    programmatically fetchable polygon). If neither is available the loader FAILS
    LOUDLY — a flood extent is never fabricated. ``drop_filename`` may be a
    ``.geojson``/``.json`` or a zipped shapefile (``.zip`` + ``shp_member``).
    """

    source_key: str
    source_name: str
    source_url: str
    license: str | None
    layer_name: str
    layer_description: str
    hdx_dataset: str | None = None
    hdx_name_contains: str | None = None
    hdx_shp_member: str | None = None  # shapefile path within the zip
    landslide_shp_member: str | None = None  # mapped landslide scars, same zip
    drop_filename: str | None = None  # under backend/data/manual/
    drop_shp_member: str | None = None  # if the drop file is a zipped shapefile


@dataclass(frozen=True)
class OutcomeReport:
    """An official situation report transcribed to ``app/etl/reference/<filename>``."""

    filename: str
    source_key: str
    source_name: str
    source_url: str
    license: str
    notes: str


@dataclass(frozen=True)
class ScenarioManifest:
    """Everything the ETL needs to build one scenario from real sources."""

    slug: str
    name: str
    hazard_type: str
    status: str
    event_date: date
    description: str
    # COD-AB adm2 P-codes scoping the scenario.
    district_pcodes: tuple[str, ...]
    # District English names, for filtering DesInventar loss records.
    district_names: tuple[str, ...]
    # Discharge, rainfall and risk window around the event (rise → peak → recession).
    event_start: date
    event_end: date
    river_points: tuple[RiverPointDef, ...]
    weather_points: tuple[WeatherPointDef, ...]
    flood_extent: FloodExtentSource
    # Per-scenario provenance keys (kept distinct so re-loading one scenario
    # never clobbers another's rows via replace-by-source).
    seed_source_key: str
    seed_source_name: str
    seed_source_url: str
    desinventar_source_key: str
    # Per-scenario source keys for point time-series (distinct rivers/points per
    # event) so re-loading one scenario never deletes another's rows.
    discharge_source_key: str
    desinventar_source_name: str = "DesInventar Sri Lanka — historical disaster loss database"
    # Loss window, when it differs from the event window.
    outcome_start: date | None = None
    outcome_end: date | None = None
    outcome_report: OutcomeReport | None = None

    @property
    def has_desinventar_outcomes(self) -> bool:
        """True when the DesInventar record covers this event's year."""
        return self.event_date.year <= DESINVENTAR_COVERAGE_END_YEAR


# ---------------------------------------------------------------------------
# 2017 — South-West Monsoon floods and landslides, Kalu Ganga basin.
# Districts: every district with a recorded death in the DesInventar event window
# (Kalutara, Ratnapura, Matara, Galle, Hambantota, Gampaha, Kegalle) plus Colombo,
# which had flooding and 26,000 people affected but no deaths.
# ---------------------------------------------------------------------------
_KALU_2017 = ScenarioManifest(
    slug="2017-sw-monsoon-kalu-ganga",
    name="2017 South-West Monsoon Floods — Kalu Ganga Basin",
    hazard_type="flood",
    status="historical",
    event_date=date(2017, 5, 26),
    description=(
        "In late May 2017 the south-west monsoon brought extreme rainfall to "
        "south-western Sri Lanka. The Kalu Ganga burst its banks, causing severe "
        "flooding and landslides across Ratnapura and Kalutara and neighbouring "
        "districts — among the worst flood disasters in the country's recent "
        "history. This scenario assembles the real admin geography, satellite flood "
        "extent, river-discharge record, rainfall, and historical loss data for the "
        "affected basin."
    ),
    district_pcodes=("LK91", "LK13", "LK31", "LK32", "LK11", "LK12", "LK33", "LK92"),
    district_names=(
        "Ratnapura",
        "Kalutara",
        "Galle",
        "Matara",
        "Colombo",
        "Gampaha",
        "Hambantota",
        "Kegalle",
    ),  # fmt: skip
    event_start=date(2017, 5, 14),
    event_end=date(2017, 6, 3),
    river_points=(
        RiverPointDef("kalu-ratnapura", "Ratnapura", "Kalu Ganga", 6.706, 80.384),
        RiverPointDef("kalu-ellagawa", "Ellagawa", "Kalu Ganga", 6.731, 80.170),
        RiverPointDef("kalu-putupaula", "Putupaula", "Kalu Ganga", 6.717, 80.100),
        RiverPointDef("kalu-millakanda", "Millakanda", "Kuda Ganga", 6.600, 80.230),
        RiverPointDef("kalu-magura", "Magura", "Kalu Ganga", 6.560, 80.100),
        RiverPointDef("kalu-kalutara", "Kalutara", "Kalu Ganga", 6.583, 79.960),
    ),
    weather_points=(
        WeatherPointDef("wx-ratnapura", "Ratnapura", 6.706, 80.384),
        WeatherPointDef("wx-kalutara", "Kalutara", 6.583, 79.960),
        WeatherPointDef("wx-galle", "Galle", 6.053, 80.220),
    ),
    flood_extent=FloodExtentSource(
        source_key="hdx-nrc-2017-flood-extent",
        source_name="Sri Lanka Floods May 2017 — flood extent (Netherlands Red Cross)",
        source_url="https://data.humdata.org/dataset/priority-index-sri-lanka-floods-may-2017",
        license=None,  # taken from the HDX dataset at fetch time
        layer_name="2017 SW monsoon flood extent (Kalu Ganga basin)",
        layer_description="Observed flood extent, May-June 2017 (dissolved, simplified).",
        hdx_dataset="priority-index-sri-lanka-floods-may-2017",
        hdx_name_contains="flood_srilanka_new",
        hdx_shp_member="flood_new.shp",
    ),
    seed_source_key="praxis-seed-manifest",
    seed_source_name="Praxis seed scenario (2017 SW monsoon floods)",
    seed_source_url="https://data.humdata.org/dataset/priority-index-sri-lanka-floods-may-2017",
    desinventar_source_key="desinventar-lka",
    discharge_source_key="openmeteo-glofas",
)


# ---------------------------------------------------------------------------
# 2016 — May floods, Kelani Ganga basin (Colombo + Gampaha + Kegalle).
# Different basin/districts than 2017 → proves scenario-agnosticism. DesInventar
# has 2016 loss records (Learn stays real). GloFAS 2016 is reanalysis (no
# forecast spread), labelled as such. The flood extent uses the drop-in file
# fallback (see docs/SCENARIOS.md for the exact source + path).
# ---------------------------------------------------------------------------
_KELANI_2016 = ScenarioManifest(
    slug="2016-may-kelani-floods",
    name="May 2016 Floods — Kelani Ganga Basin",
    hazard_type="flood",
    status="historical",
    event_date=date(2016, 5, 17),
    description=(
        "In mid-May 2016 tropical storm 'Roanu' rains sent the Kelani Ganga to "
        "record levels, flooding Colombo and Gampaha and triggering the deadly "
        "Aranayake landslide in Kegalle. It was Sri Lanka's worst flood disaster of "
        "the decade before 2017. This scenario assembles the real admin geography, "
        "satellite flood extent, river-discharge record, rainfall, and historical "
        "loss data for the Kelani basin."
    ),
    district_pcodes=("LK11", "LK12", "LK92", "LK13"),
    district_names=("Colombo", "Gampaha", "Kegalle", "Kalutara"),
    event_start=date(2016, 5, 14),
    event_end=date(2016, 5, 25),
    river_points=(
        RiverPointDef("kelani-nagalagam", "Nagalagam Street", "Kelani Ganga", 6.949, 79.877),
        RiverPointDef("kelani-hanwella", "Hanwella", "Kelani Ganga", 6.902, 80.083),
        RiverPointDef("kelani-glencourse", "Glencourse", "Kelani Ganga", 6.978, 80.201),
        RiverPointDef("kelani-kithulgala", "Kithulgala", "Kelani Ganga", 6.992, 80.408),
        RiverPointDef("kelani-deraniyagala", "Deraniyagala", "Seethawaka Ganga", 6.926, 80.336),
    ),
    weather_points=(
        WeatherPointDef("wx-colombo", "Colombo", 6.927, 79.861),
        WeatherPointDef("wx-gampaha", "Gampaha", 7.091, 79.994),
        WeatherPointDef("wx-kegalle", "Kegalle", 7.251, 80.346),
    ),
    flood_extent=FloodExtentSource(
        source_key="unosat-2016-kelani-flood-extent",
        source_name="Sri Lanka Floods May 2016 — flood extent (Sentinel Asia / UNOSAT)",
        source_url="https://sentinel-asia.org/EO/2016/article20160515LK.html",
        license="See source (Sentinel Asia emergency obs.; UNOSAT/UNITAR CC BY 3.0 IGO typical)",
        layer_name="2016 May flood extent (Kelani Ganga basin)",
        layer_description="Observed flood extent, May 2016 (dissolved, simplified).",
        # No programmatically fetchable VECTOR exists (verified 2026-10-31): the old
        # HDX dataset 404s; Sentinel Asia's 2016 LK products are RASTER maps only
        # (JPEG/PDF); World Bank/HDX/UNOSAT publish no open 2016 vector. A real
        # inundation-extent vector must be obtained via a UNOSAT/DMC GIS-data request
        # and dropped in — never vectorise a map image. See docs/SCENARIOS.md.
        drop_filename="kelani-2016-flood-extent.geojson",
    ),
    seed_source_key="praxis-seed-manifest-2016",
    seed_source_name="Praxis seed scenario (2016 May Kelani floods)",
    seed_source_url="https://sentinel-asia.org/EO/2016/article20160515LK.html",
    desinventar_source_key="desinventar-lka-2016",
    discharge_source_key="openmeteo-glofas-2016",
)


# ---------------------------------------------------------------------------
# 2024 — June South-West Monsoon floods, south-western Sri Lanka.
# Second COMPLETE real scenario (a fetchable UNOSAT Sentinel-1 vector extent).
# Districts derived SPATIALLY (flood extent ∩ COD-AB adm2, ≥ 1 km² flooded);
# see docs/SCENARIOS.md. Event is post-2019, so DesInventar has NO outcomes →
# Learn shows the no-outcomes state (has_desinventar_outcomes = False).
# ---------------------------------------------------------------------------
_SWM_2024 = ScenarioManifest(
    slug="2024-jun-sw-monsoon-floods",
    name="June 2024 South-West Monsoon Floods — South-West Sri Lanka",
    hazard_type="flood",
    status="historical",
    event_date=date(2024, 6, 4),
    description=(
        "In early June 2024 the south-west monsoon brought intense rainfall to "
        "south-western Sri Lanka, flooding the Kalu, Nilwala, Gin and Kelani river "
        "basins across the Western and Southern provinces. This scenario uses the "
        "real UNOSAT satellite flood extent (Sentinel-1, 04 Jun 2024), the admin "
        "geography, river-discharge record and rainfall for the affected basins. "
        "It post-dates the DesInventar record, so no recorded losses per district are "
        "available for the Learn stage."
    ),
    # Derived spatially (extent ∩ adm2, ≥1 km² flooded), ordered by flooded area:
    # Matara 31.9, Kalutara 26.4, Gampaha 26.1, Galle 11.0, Hambantota 10.2,
    # Ratnapura 9.0, Colombo 8.9 km².
    district_pcodes=("LK32", "LK13", "LK12", "LK31", "LK33", "LK91", "LK11"),
    district_names=("Matara", "Kalutara", "Gampaha", "Galle", "Hambantota", "Ratnapura", "Colombo"),
    event_start=date(2024, 5, 30),
    event_end=date(2024, 6, 12),
    # GloFAS points on the major rivers draining the affected districts.
    river_points=(
        RiverPointDef("kalu-ratnapura-2024", "Ratnapura", "Kalu Ganga", 6.706, 80.384),
        RiverPointDef("kalu-kalutara-2024", "Kalutara (lower Kalu)", "Kalu Ganga", 6.585, 80.040),
        RiverPointDef("nilwala-matara-2024", "Matara", "Nilwala Ganga", 5.985, 80.550),
        RiverPointDef("gin-baddegama-2024", "Baddegama", "Gin Ganga", 6.170, 80.185),
        RiverPointDef("kelani-hanwella-2024", "Hanwella", "Kelani Ganga", 6.902, 80.083),
    ),
    # One rainfall sample point per affected district (principal town).
    weather_points=(
        WeatherPointDef("wx-colombo-2024", "Colombo", 6.927, 79.861),
        WeatherPointDef("wx-gampaha-2024", "Gampaha", 7.091, 79.994),
        WeatherPointDef("wx-kalutara-2024", "Kalutara", 6.583, 79.960),
        WeatherPointDef("wx-galle-2024", "Galle", 6.053, 80.220),
        WeatherPointDef("wx-matara-2024", "Matara", 5.949, 80.535),
        WeatherPointDef("wx-ratnapura-2024", "Ratnapura", 6.706, 80.384),
        WeatherPointDef("wx-hambantota-2024", "Hambantota", 6.124, 81.118),
    ),
    flood_extent=FloodExtentSource(
        source_key="unosat-2024-fl20240603-flood-extent",
        source_name="UNOSAT FL20240603LKA — Sentinel-1 flood extent, 04 Jun 2024 (SW Sri Lanka)",
        source_url="https://data.humdata.org/dataset/unosat-live-web-map-floods-in-sri-lanka",
        license="CC BY 3.0 IGO (UNOSAT / UNITAR)",
        layer_name="2024 June flood extent (Sentinel-1, 04 Jun 2024)",
        layer_description=(
            "UNOSAT Sentinel-1 satellite-detected FLOOD class, single snapshot "
            "2024-06-04 (EventCode FL20240603LKA, GDACS 1102660); excludes permanent "
            "water. Clipped to scenario bbox, dissolved and simplified. A single-date "
            "snapshot of an evolving event, not the total event footprint."
        ),
        hdx_dataset="unosat-live-web-map-floods-in-sri-lanka",
        hdx_name_contains="FL20240603LKA_SHP",
        hdx_shp_member="FL20240603LKA_SHP/S1_20240604_FloodExtent_SouthWest_SriLanka.shp",
    ),
    seed_source_key="praxis-seed-manifest-2024",
    seed_source_name="Praxis seed scenario (2024 June SW-monsoon floods)",
    seed_source_url="https://data.humdata.org/dataset/unosat-live-web-map-floods-in-sri-lanka",
    desinventar_source_key="desinventar-lka-2024",
    discharge_source_key="openmeteo-glofas-2024",
)


# ---------------------------------------------------------------------------
# 2025 — Cyclone Ditwah. Landfall 28 November; floods in the lowlands and, far
# deadlier, landslides across the central highlands. All 25 districts reported
# losses, so the scenario covers the whole island.
# ---------------------------------------------------------------------------
_DITWAH_2025 = ScenarioManifest(
    slug="2025-nov-cyclone-ditwah",
    name="Cyclone Ditwah, November 2025",
    hazard_type="cyclone",
    status="historical",
    event_date=date(2025, 11, 28),
    description=(
        "Cyclone Ditwah made landfall on 28 November 2025 and became Sri Lanka's "
        "deadliest disaster since the 2004 tsunami. Rivers flooded across the north, "
        "east and west, but most deaths came from landslides in Kandy, Nuwara Eliya and "
        "Badulla. The scenario uses UNOSAT's satellite water extent, the Disaster "
        "Management Centre's district loss table and IDMC displacement figures."
    ),
    district_pcodes=(
        "LK11",
        "LK12",
        "LK13",
        "LK21",
        "LK22",
        "LK23",
        "LK31",
        "LK32",
        "LK33",
        "LK41",
        "LK42",
        "LK43",
        "LK44",
        "LK45",
        "LK51",
        "LK52",
        "LK53",
        "LK61",
        "LK62",
        "LK71",
        "LK72",
        "LK81",
        "LK82",
        "LK91",
        "LK92",
    ),  # fmt: skip
    district_names=(
        "Colombo",
        "Gampaha",
        "Kalutara",
        "Kandy",
        "Matale",
        "Nuwara Eliya",
        "Galle",
        "Matara",
        "Hambantota",
        "Jaffna",
        "Mannar",
        "Vavuniya",
        "Mullaitivu",
        "Kilinochchi",
        "Batticaloa",
        "Ampara",
        "Trincomalee",
        "Kurunegala",
        "Puttalam",
        "Anuradhapura",
        "Polonnaruwa",
        "Badulla",
        "Monaragala",
        "Ratnapura",
        "Kegalle",
    ),  # fmt: skip
    event_start=date(2025, 11, 22),
    event_end=date(2025, 12, 7),
    river_points=(
        RiverPointDef("kelani-hanwella-2025", "Hanwella", "Kelani Ganga", 6.902, 80.083),
        RiverPointDef("mahaweli-peradeniya-2025", "Peradeniya", "Mahaweli Ganga", 7.262, 80.595),
        RiverPointDef("mahaweli-manampitiya-2025", "Manampitiya", "Mahaweli Ganga", 7.913, 81.087),
        RiverPointDef("deduru-chilaw-2025", "Chilaw", "Deduru Oya", 7.603, 79.806),
        RiverPointDef("malwathu-thanthirimale-2025", "Thanthirimale", "Malwathu Oya", 8.58, 80.27),
    ),
    weather_points=(
        WeatherPointDef("wx-kandy-2025", "Kandy", 7.291, 80.636),
        WeatherPointDef("wx-nuwara-eliya-2025", "Nuwara Eliya", 6.950, 80.789),
        WeatherPointDef("wx-badulla-2025", "Badulla", 6.989, 81.056),
        WeatherPointDef("wx-colombo-2025", "Colombo", 6.927, 79.861),
        WeatherPointDef("wx-puttalam-2025", "Puttalam", 8.036, 79.828),
        WeatherPointDef("wx-trincomalee-2025", "Trincomalee", 8.571, 81.233),
    ),
    flood_extent=FloodExtentSource(
        source_key="unosat-2025-fl20251128-flood-extent",
        source_name="UNOSAT FL20251128LKA: multi-sensor flood extent, 26 Nov to 2 Dec 2025",
        source_url=(
            "https://data.humdata.org/dataset/"
            "unosat-live-web-map-cyclone-ditwah-and-floods-in-sri-lanka-november-2025"
        ),
        license="CC BY-SA (UNOSAT / UNITAR)",
        layer_name="Cyclone Ditwah flood extent (26 Nov to 2 Dec 2025)",
        layer_description=(
            "UNOSAT cumulative satellite-detected flood water, multi-sensor, 26 November to "
            "2 December 2025 (EventCode FL20251128LKA); excludes permanent water."
        ),
        hdx_dataset="unosat-live-web-map-cyclone-ditwah-and-floods-in-sri-lanka-november-2025",
        hdx_name_contains="FL20251128LKA_SHP",
        hdx_shp_member=(
            "FL20251128LKA_SHP/Multisensors_20251126_20251202_FloodExtent_SriLanka.shp"
        ),
        landslide_shp_member="FL20251128LKA_SHP/S2_20251130_20251202_LandslideExtent.shp",
    ),
    seed_source_key="praxis-seed-manifest-2025",
    seed_source_name="Praxis seed scenario (Cyclone Ditwah 2025)",
    seed_source_url="https://reliefweb.int/disaster/tc-2025-000218-lka",
    desinventar_source_key="desinventar-lka-2025",
    discharge_source_key="openmeteo-glofas-2025",
    outcome_report=OutcomeReport(
        filename="ditwah_2025_dmc_sitrep.csv",
        source_key="dmc-sitrep-2025-12-10",
        source_name="DMC situation report, 10 December 2025 06:00 (Cyclone Ditwah)",
        source_url=(
            "https://www.dmc.gov.lk/images/dmcreports/"
            "Situation_Report_at_0600hrs_on_2025__1765327545.pdf"
        ),
        license="Government of Sri Lanka, Disaster Management Centre (public report)",
        notes=(
            "Deaths, missing, affected and housing damage per district as published; the "
            "toll rose slightly afterwards (643 by 16 December). Displaced persons come from "
            "IDMC Internal Displacement Updates (CC BY-IGO)."
        ),
    ),
)


SCENARIOS: dict[str, ScenarioManifest] = {
    _KALU_2017.slug: _KALU_2017,
    _KELANI_2016.slug: _KELANI_2016,
    _SWM_2024.slug: _SWM_2024,
    _DITWAH_2025.slug: _DITWAH_2025,
}

# The scenario used when a slug is not specified (keeps single-arg callers and
# the demo showcase pointed at 2017).
DEFAULT_SLUG = _KALU_2017.slug


def get_manifest(slug: str | None = None) -> ScenarioManifest:
    """Return the manifest for ``slug`` (or the default). Fails loudly if unknown."""
    key = slug or DEFAULT_SLUG
    try:
        return SCENARIOS[key]
    except KeyError as exc:
        known = ", ".join(SCENARIOS)
        raise KeyError(f"Unknown scenario slug '{key}'. Known: {known}") from exc


def all_slugs() -> tuple[str, ...]:
    """Every scenario slug, in registry order."""
    return tuple(SCENARIOS)


def all_district_pcodes() -> tuple[str, ...]:
    """Union of every scenario's district P-codes (for the shared admin load)."""
    seen: dict[str, None] = {}
    for man in SCENARIOS.values():
        for pcode in man.district_pcodes:
            seen[pcode] = None
    return tuple(seen)
