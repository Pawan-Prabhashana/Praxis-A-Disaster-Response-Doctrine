"""Praxis data CLI.

Run with: ``uv run python -m app.cli <command>``.

Commands:
  seed-scenario, seed-all   load everything one scenario (or every scenario) needs
  demo-seed                 create the showcase playbooks
  data-report               row counts per table with source and real/synthetic status
  dataset-report            coverage and missingness of the national loss record
  ingest <layer>            run one pipeline
  ml build-data | train     rebuild the packaged training data; train and evaluate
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
    osm,
    outcomes,
    report,
    seed,
)
from app.ingest.scenario import ensure_scenario

app = typer.Typer(
    help="Praxis data and model CLI.", no_args_is_help=True, pretty_exceptions_show_locals=False
)
ingest_app = typer.Typer(help="Individual ingestion pipelines.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
ml_app = typer.Typer(help="District risk model.", no_args_is_help=True)
app.add_typer(ml_app, name="ml")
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


@ingest_app.command("desinventar")
def cmd_desinventar(
    scenario: str | None = _ScenarioOpt,
) -> None:
    """Attach historical incidents to a scenario (needs `ingest impact`)."""
    _emit("desinventar", desinventar.run_desinventar(scenario))


@ingest_app.command("outcomes")
def cmd_outcomes(scenario: str | None = _ScenarioOpt) -> None:
    """Load recorded losses per district for a scenario's event window."""
    _emit("outcomes", outcomes.run_outcomes(scenario))


@ingest_app.command("landslide")
def cmd_landslide() -> None:
    """Ingest landslide susceptibility (NBRO file if provided, else NASA)."""
    _emit("landslide", landslide.run_landslide())


@ingest_app.command("gdacs")
def cmd_gdacs() -> None:
    """Ingest current GDACS alerts as reference incidents."""
    _emit("gdacs", gdacs.run_gdacs())


@ingest_app.command("impact")
def cmd_impact(force: bool = typer.Option(False, help="Re-download the export.")) -> None:
    """Load the NATIONAL DesInventar hydromet record into impact_record."""
    _emit("impact (national)", impact.run_impact(force=force))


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


@app.command("dataset-report")
def cmd_dataset_report() -> None:
    """Print coverage and missingness of the national loss record."""
    from app.ingest.dataset_report import build_dataset_report

    _emit("national loss record", build_dataset_report())


@ml_app.command("build-data")
def cmd_ml_build_data() -> None:
    """Rebuild the packaged training data from CHIRPS, DesInventar, DEM and NASA."""
    from app.ml.build_data import build_all

    _emit("ml build-data", build_all())


@ml_app.command("train")
def cmd_ml_train(
    check: bool = typer.Option(False, help="Fail if the committed scores are not reproduced."),
) -> None:
    """Cross-validate, refit and write the model artefacts."""
    from app.ml.model import load_model
    from app.ml.train import train

    committed = load_model().spec["evaluation"]
    report = train()
    for hazard in ("flood", "landslide"):
        result = report[hazard]
        table = Table(title=f"{hazard}: 2010-2019 out of fold", header_style="bold")
        for column in ("Model", "Average precision", "ROC AUC"):
            table.add_column(column)
        for name, metrics in result["candidates"].items():
            marker = " (shipped)" if name == result["chosen"] else ""
            table.add_row(
                name + marker, f"{metrics['average_precision']:.3f}", f"{metrics['roc_auc']:.3f}"
            )
        console.print(table)
        if check:
            _require_same_scores(hazard, committed[hazard]["candidates"], result["candidates"])


def _require_same_scores(hazard: str, committed: dict, fresh: dict) -> None:
    """Allow only the last-digit drift that different CPUs can cause."""
    for name, scores in committed.items():
        for metric in ("average_precision", "roc_auc"):
            if abs(scores[metric] - fresh[name][metric]) > 0.005:
                console.print(
                    f"[red]{hazard} {name} {metric}: committed {scores[metric]}, "
                    f"retrained {fresh[name][metric]}[/]"
                )
                raise typer.Exit(1)


@app.command("demo-seed")
def cmd_demo_seed() -> None:
    """Create or refresh the showcase playbooks for every loaded scenario."""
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
