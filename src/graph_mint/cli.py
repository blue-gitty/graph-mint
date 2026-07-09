from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .runner import (
    CoverageReport,
    ScenarioRunReport,
    run_scenarios,
    simulate_graph,
    validate_graph,
)
from .schemas import GraphLoadError, load_graph
from .scenarios import ScenarioLoadError, default_scenarios_path, load_scenarios

app = typer.Typer(no_args_is_help=True)
console = Console()


def _scenario_title(name: str, scenario) -> Text:
    if scenario.expect_failure:
        stage = scenario.expected_failure_stage or "failure"
        return Text.assemble(
            ("Scenario: ", "bold"),
            (name, "bold yellow"),
            ("  [debug / expected ", "dim"),
            (stage, "yellow"),
            ("]", "dim"),
        )
    return Text.assemble(
        ("Scenario: ", "bold"),
        (name, "bold green"),
        ("  [success path]", "dim green"),
    )


def _result_cell(ok: bool) -> Text:
    return Text("pass" if ok else "fail", style="green" if ok else "red bold")


def _print_scenario_outcome(scenario, passed: bool) -> None:
    if scenario.expect_failure:
        if passed:
            stage = scenario.expected_failure_stage or "failure"
            console.print(
                f"[yellow]PASS[/yellow] [dim]- expected {stage} failure reproduced[/dim]"
            )
        else:
            console.print("[red bold]FAIL[/red bold] [dim]- expected failure did not match[/dim]")
    elif passed:
        console.print("[green]PASS[/green] [dim]- success path[/dim]")
    else:
        console.print("[red bold]FAIL[/red bold] [dim]- success path regression[/dim]")


def parse_inputs(values: list[str]) -> dict[str, str]:
    data = {}
    for item in values:
        key, value = item.split('=', 1)
        data[key] = value
    return data


def _load_or_exit(path: str):
    try:
        return load_graph(path)
    except GraphLoadError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc


@app.command()
def validate(path: str):
    graph = _load_or_exit(path)
    report = validate_graph(graph)
    table = Table(title=f"Validation Report: {graph.graph_id}")
    table.add_column('Code')
    table.add_column('Type')
    table.add_column('Message')
    if not report.issues:
        table.add_row('', 'ok', 'No issues found')
    for issue in report.issues:
        table.add_row(issue.code, issue.level, issue.message)
    console.print(table)
    raise typer.Exit(code=0 if report.ok else 1)


@app.command()
def simulate(path: str, input: list[str] = typer.Option(None, '--input')):
    graph = _load_or_exit(path)
    result = simulate_graph(graph, parse_inputs(input or []))
    console.print(json.dumps({
        'ended_at': result.ended_at,
        'success': result.success,
        'final_state': result.final_state,
        'trace': [step.__dict__ for step in result.trace],
        'issues': [issue.model_dump() for issue in result.issues],
    }, indent=2))


def _print_scenario_report(scenario, run: ScenarioRunReport) -> None:
    table = Table(title=_scenario_title(run.name, scenario), show_header=True, header_style="bold")
    table.add_column("Check")
    table.add_column("Result", justify="center")
    table.add_column("Detail")
    for check in run.checks:
        table.add_row(check.name, _result_cell(check.passed), check.detail)
    console.print(table)
    if run.description:
        console.print(f"[dim]{run.description}[/dim]")
    _print_scenario_outcome(scenario, run.passed)


def _print_coverage_summary(coverage: CoverageReport) -> None:
    table = Table(title="Coverage Summary", header_style="bold")
    table.add_column("Metric")
    table.add_column("Value")
    table.add_row(
        "scenarios",
        Text.assemble(
            (f"{coverage.passed_count}/{coverage.scenario_count} passed", "bold"),
            (
                f"  ({coverage.success_path_count} success, {coverage.debug_path_count} debug)",
                "dim",
            ),
        ),
    )
    table.add_row("nodes covered", f"{len(coverage.visited_nodes)}/{coverage.node_count}")
    table.add_row("edges covered", f"{len(coverage.taken_edge_ids)}/{coverage.edge_count}")
    table.add_row(
        "terminals reached",
        ", ".join(coverage.terminal_states) if coverage.terminal_states else "none",
    )
    uncovered_nodes_value = ", ".join(coverage.uncovered_nodes) if coverage.uncovered_nodes else "none"
    table.add_row(
        "uncovered nodes",
        Text(uncovered_nodes_value, style="yellow" if coverage.uncovered_nodes else "green"),
    )
    uncovered_edges_value = (
        "\n".join(
            f"{edge.id}: {edge.source} -> {edge.target}" for edge in coverage.uncovered_edges
        )
        if coverage.uncovered_edges
        else "none"
    )
    table.add_row(
        "uncovered edges",
        Text(uncovered_edges_value, style="yellow" if coverage.uncovered_edges else "green"),
    )
    console.print(table)


@app.command()
def run(
    path: str,
    scenario: str | None = typer.Option(None, "--scenario", help="Named scenario to run"),
    scenarios_path: str | None = typer.Option(
        None,
        "--scenarios",
        help="Path to scenarios YAML (default: <graph>_scenarios.yaml)",
    ),
    all_scenarios: bool = typer.Option(False, "--all", help="Run every scenario in the file"),
):
    graph = _load_or_exit(path)
    scenario_file_path = Path(scenarios_path or default_scenarios_path(path))
    try:
        scenarios_file = load_scenarios(scenario_file_path)
    except ScenarioLoadError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc
    if all_scenarios:
        names = sorted(scenarios_file.scenarios.keys())
    elif scenario:
        if scenario not in scenarios_file.scenarios:
            console.print(f"[red]Unknown scenario '{scenario}'. Available: {', '.join(sorted(scenarios_file.scenarios))}[/red]")
            raise typer.Exit(code=1)
        names = [scenario]
    else:
        console.print("[red]Provide --scenario <name> or --all[/red]")
        raise typer.Exit(code=1)

    try:
        suite = run_scenarios(graph, scenarios_file, names, scenario_file_path.parent)
    except GraphLoadError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    runs_by_name = {run.name: run for run in suite.runs}
    for name in names:
        _print_scenario_report(scenarios_file.scenarios[name], runs_by_name[name])
    if all_scenarios and suite.coverage is not None:
        _print_coverage_summary(suite.coverage)
    raise typer.Exit(code=0 if suite.ok else 1)


if __name__ == '__main__':
    app()
