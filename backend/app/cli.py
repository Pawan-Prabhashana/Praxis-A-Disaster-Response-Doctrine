"""Praxis data CLI.

Run with: ``uv run python -m app.cli <command>``.

Commands:
  ingest admin | osm | flood | weather | hazard-flood | desinventar | landslide | gdacs
  ingest scenario        (re)create the seed scenario (requires admin loaded)
  seed-scenario          run the full seed pipeline end to end
  data-report            print row counts per table with source + real/synthetic
"""

from __future__ import annotations

import typer
from rich.console import Console
from rich.table import Table

from app.db.sync_session import sync_session
from app.ingest import (
    admin,
    closures,
    desinventar,
    flood,
    gdacs,
    hazard_flood,
    impact,
    landslide,
    national_weather,
    osm,
    report,
    seed,
    static_features,
    weather,
)
from app.ingest.scenario import ensure_scenario

app = typer.Typer(help="Praxis geospatial data ingestion CLI.", no_args_is_help=True)
ingest_app = typer.Typer(help="Individual ingestion pipelines.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
console = Console()


def _emit(title: str, result: dict[str, object]) -> None:
    console.print(f"[bold green]✓[/] {title}")
    for key, value in result.items():
        console.print(f"    {key}: [cyan]{value}[/]")


@ingest_app.command("admin")
def cmd_admin(force: bool = typer.Option(False, help="Re-download source files.")) -> None:
    """Ingest COD-AB admin boundaries + COD-PS population."""
    _emit("admin", admin.run_admin(force=force))


_ScenarioOpt = typer.Option(None, "--scenario", "-s", help="Scenario slug (default: 2017).")


@ingest_app.command("scenario")
def cmd_scenario(scenario: str | None = _ScenarioOpt) -> None:
    """Create/refresh a scenario (requires admin regions loaded)."""
    with sync_session() as session:
        row = ensure_scenario(session, scenario)
    _emit("scenario", {"scenario": 1, "slug": row.slug})


@ingest_app.command("hazard-flood")
def cmd_hazard_flood(
    scenario: str | None = _ScenarioOpt,
    force: bool = typer.Option(False, help="Re-download source files."),
) -> None:
    """Ingest a scenario's flood extent as a hazard layer."""
    _emit("hazard-flood", hazard_flood.run_hazard_flood(scenario, force=force))


@ingest_app.command("osm")
def cmd_osm(force: bool = typer.Option(False, help="Bypass the Overpass cache.")) -> None:
    """Ingest OSM candidate shelters and roads."""
    _emit("osm", osm.run_osm(force=force))


@ingest_app.command("flood")
def cmd_flood(scenario: str | None = _ScenarioOpt) -> None:
    """Ingest GloFAS reanalysis river discharge for the event window."""
    _emit("flood", flood.run_discharge(scenario))


@ingest_app.command("weather")
def cmd_weather(scenario: str | None = _ScenarioOpt) -> None:
    """Ingest daily weather for the event window."""
    _emit("weather", weather.run_weather(scenario))


@ingest_app.command("desinventar")
def cmd_desinventar(
    scenario: str | None = _ScenarioOpt,
    force: bool = typer.Option(False, help="Re-download the export."),
) -> None:
    """Ingest historical flood/landslide incidents (DesInventar)."""
    _emit("desinventar", desinventar.run_desinventar(scenario, force=force))


@ingest_app.command("landslide")
def cmd_landslide() -> None:
    """Ingest NBRO landslide zonation (real if provided, else flagged synthetic)."""
    _emit("landslide", landslide.run_landslide())


@ingest_app.command("gdacs")
def cmd_gdacs() -> None:
    """Ingest current GDACS alerts as reference incidents."""
    _emit("gdacs", gdacs.run_gdacs())


@ingest_app.command("impact")
def cmd_impact(force: bool = typer.Option(False, help="Re-download the export.")) -> None:
    """Load the NATIONAL DesInventar hydromet record into impact_record."""
    _emit("impact (national)", impact.run_impact(force=force))


@ingest_app.command("national-weather")
def cmd_national_weather(
    force: bool = typer.Option(False, help="Bypass the per-point cache."),
) -> None:
    """Load ERA5-Land area-weighted daily precipitation per district (resumable)."""
    _emit("national-weather", national_weather.run_national_weather(force=force))


@ingest_app.command("static-features")
def cmd_static_features() -> None:
    """Compute per-district static terrain/exposure features (DEM + NASA + COD)."""
    _emit("static-features", static_features.run_static_features())


@ingest_app.command("closures")
def cmd_closures(scenario: str | None = _ScenarioOpt) -> None:
    """Derive scenario road closures from the flood extent (flagged synthetic)."""
    _emit("closures", closures.run_closures(scenario))


@app.command("seed-scenario")
def cmd_seed(
    scenario: str | None = _ScenarioOpt,
    force: bool = typer.Option(False, help="Re-download source files."),
) -> None:
    """Run the full data load for ONE scenario, end to end."""
    _emit("seed-scenario complete", seed.seed_scenario(scenario, force=force))


@app.command("seed-all")
def cmd_seed_all(force: bool = typer.Option(False, help="Re-download source files.")) -> None:
    """Run the full data load for EVERY registered scenario."""
    _emit("seed-all complete", seed.seed_all(force=force))


@app.command("data-national")
def cmd_data_national(force: bool = typer.Option(False, help="Re-download sources.")) -> None:
    """Build the national training-data foundation end to end (resumable).

    Requires admin regions loaded. Loads: national impact_record, ERA5-Land
    district daily weather (resumable/quota-aware), static features (needs the
    DEM + NASA susceptibility drop-ins), and the real landslide layer. Any
    sub-task whose source is missing fails loudly with manual instructions; the
    others still run.
    """
    results: dict[str, object] = {}
    _emit("admin", admin.run_admin(force=force))
    results.update(impact.run_impact(force=force))
    results.update(national_weather.run_national_weather(force=force))
    for name, fn in (("static-features", static_features.run_static_features),
                     ("landslide", landslide.run_landslide)):  # fmt: skip
        try:
            results.update(fn())
        except (static_features.StaticRasterUnavailableError,
                landslide.LandslideSusceptibilityUnavailableError) as exc:  # fmt: skip
            console.print(f"[yellow]⚠ {name} skipped[/]: {exc}")
            results[f"{name}_status"] = "PENDING_FILE_DROP"
    _emit("data-national", results)


@app.command("dataset-report")
def cmd_dataset_report() -> None:
    """Print the national dataset report (coverage, missingness, base rates)."""
    from app.ingest.dataset_report import build_dataset_report

    r = build_dataset_report()
    console.print(f"[bold]impact_record[/]: {r.impact_rows:,} rows "
                  f"({r.impact_date_min} → {r.impact_date_max})")  # fmt: skip
    console.print(f"  crosswalk matched: {r.crosswalk_matched:,} "
                  f"([green]{r.crosswalk_match_rate}%[/])")  # fmt: skip
    console.print(f"  by event_type: {r.by_event_type}")
    console.print(f"  by reporting era: {r.by_era}")
    miss = ", ".join(f"{k} {v}%" for k, v in r.missingness.items())
    console.print(f"  missingness (NULL share): {miss}")
    if r.by_district:
        top = ", ".join(f"{p}={n}/{d}d" for p, n, d in r.by_district[:5])
        console.print(f"  top districts (records/deaths): {top}")
    console.print(f"[bold]district_daily_weather[/]: {r.weather_rows:,} rows "
                  f"({r.weather_date_min} → {r.weather_date_max}); "
                  f"{r.weather_districts} districts")  # fmt: skip
    console.print(f"[bold]district_static_features[/]: {r.static_rows} rows")


@app.command("demo-seed")
def cmd_demo_seed() -> None:
    """Ensure the two showcase playbooks + fixed-seed stress runs exist (idempotent)."""
    from app.services.demo.seed import seed_demo

    _emit("demo-seed complete", seed_demo())


@app.command("data-report")
def cmd_report() -> None:
    """Print row counts per table with source and real/synthetic status."""
    rows = report.build_report()
    table = Table(title="Praxis data ledger", header_style="bold")
    table.add_column("Table")
    table.add_column("Source")
    table.add_column("Kind")
    table.add_column("Rows", justify="right")

    total_real = 0
    total_synth = 0
    for r in rows:
        kind = "[yellow]SYNTHETIC[/]" if r.is_synthetic else "[green]real[/]"
        table.add_row(r.table, r.source, kind, f"{r.rows:,}")
        if r.is_synthetic:
            total_synth += r.rows
        else:
            total_real += r.rows

    console.print(table)
    console.print(
        f"Total real rows: [green]{total_real:,}[/]  |  "
        f"Total synthetic rows: [yellow]{total_synth:,}[/]"
    )


if __name__ == "__main__":
    app()
