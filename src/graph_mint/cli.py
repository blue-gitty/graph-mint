from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .issues import Issue
from .schemas import GraphLoadError, load_graph
from .scenarios import FailureStage, ScenarioLoadError, default_scenarios_path, load_scenarios
from .simulator import GraphSimulator, SimulationResult
from .types import GraphSpec
from .validator import GraphValidator

app = typer.Typer(no_args_is_help=True)
console = Console()


@dataclass
class ScenarioRun:
    name: str
    passed: bool
    result: SimulationResult | None
    issues: list[Issue]
    expect_failure: bool = False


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


def _format_issue_summary(issues: list[Issue]) -> str:
    return "\n".join(f"{issue.code}: {issue.message}" for issue in issues)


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
    report = GraphValidator().validate(graph)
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
    simulator = GraphSimulator(graph)
    result = simulator.simulate(parse_inputs(input or []))
    console.print(json.dumps({
        'ended_at': result.ended_at,
        'success': result.success,
        'final_state': result.final_state,
        'trace': [step.__dict__ for step in result.trace],
        'issues': [issue.model_dump() for issue in result.issues],
    }, indent=2))


def _failure_matches(
    scenario,
    stage: FailureStage,
    issues: list[Issue],
) -> tuple[bool, str]:
    if not scenario.expect_failure:
        return False, "scenario does not expect failure"
    if scenario.expected_failure_stage is not None and scenario.expected_failure_stage != stage:
        return False, f"expected {scenario.expected_failure_stage!r}, got {stage!r}"
    actual_codes = {issue.code for issue in issues}
    expected_codes = set(scenario.expected_issue_codes)
    if expected_codes and not expected_codes.issubset(actual_codes):
        return (
            False,
            f"expected codes {sorted(expected_codes)}, got {sorted(actual_codes)}",
        )
    return True, _format_issue_summary(issues)


def _assertion_issues(result: SimulationResult, expect) -> list[Issue]:
    trace_nodes = [step.node_id for step in result.trace]
    issues: list[Issue] = []

    expected_success = True if expect.success is None else expect.success
    if result.success is not expected_success:
        issues.append(
            Issue.assertion(
                code="ASSERTION_SUCCESS_MISMATCH",
                level="error",
                message=f"expected success={expected_success!r}, got {result.success!r}",
                details={"expected": expected_success, "actual": result.success},
            )
        )

    expected_ended_at = "END" if expect.ended_at is None else expect.ended_at
    if result.ended_at != expected_ended_at:
        issues.append(
            Issue.assertion(
                code="ASSERTION_ENDED_AT_MISMATCH",
                level="error",
                message=f"expected ended_at={expected_ended_at!r}, got {result.ended_at!r}",
                details={"expected": expected_ended_at, "actual": result.ended_at},
            )
        )

    for key, expected_value in expect.final_state.items():
        actual = result.final_state.get(key)
        if actual != expected_value:
            issues.append(
                Issue.assertion(
                    code="ASSERTION_FINAL_STATE_MISMATCH",
                    level="error",
                    message=f"expected final_state.{key}={expected_value!r}, got {actual!r}",
                    state_key=key,
                    details={"expected": expected_value, "actual": actual},
                )
            )
    if expect.trace:
        if trace_nodes != expect.trace:
            issues.append(
                Issue.assertion(
                    code="ASSERTION_TRACE_MISMATCH",
                    level="error",
                    message=f"expected trace {expect.trace}, got {trace_nodes}",
                    trace=trace_nodes,
                    details={"expected": expect.trace, "actual": trace_nodes},
                )
            )
    return issues


def _scenario_graph(base_graph: GraphSpec, scenario, scenarios_dir: Path) -> GraphSpec:
    if scenario.graph is None:
        return base_graph
    graph_path = Path(scenario.graph)
    if not graph_path.is_absolute():
        graph_path = scenarios_dir / graph_path
    return _load_or_exit(str(graph_path))


def _run_scenario(
    base_graph: GraphSpec,
    scenario_name: str,
    scenario,
    scenarios_dir: Path,
) -> ScenarioRun:
    graph = _scenario_graph(base_graph, scenario, scenarios_dir)
    report = GraphValidator().validate(graph)
    table = Table(title=_scenario_title(scenario_name, scenario), show_header=True, header_style="bold")
    table.add_column("Check")
    table.add_column("Result", justify="center")
    table.add_column("Detail")

    def add_check(name: str, ok: bool, detail: str) -> None:
        table.add_row(name, _result_cell(ok), detail)

    if not report.ok:
        issues = [issue for issue in report.issues if issue.level == "error"]
        matched, match_detail = _failure_matches(scenario, "validation", issues)
        add_check("validation", matched, match_detail)
        console.print(table)
        if scenario.description:
            console.print(f"[dim]{scenario.description}[/dim]")
        _print_scenario_outcome(scenario, matched)
        return ScenarioRun(
            name=scenario_name,
            passed=matched,
            result=None,
            issues=issues,
            expect_failure=scenario.expect_failure,
        )

    add_check("validation", True, "graph validates without errors")
    if scenario.expect_failure and scenario.expected_failure_stage == "validation":
        add_check(
            "expected validation failure",
            False,
            "validation completed without errors",
        )
        console.print(table)
        if scenario.description:
            console.print(f"[dim]{scenario.description}[/dim]")
        _print_scenario_outcome(scenario, False)
        return ScenarioRun(
            name=scenario_name,
            passed=False,
            result=None,
            issues=[],
            expect_failure=scenario.expect_failure,
        )

    simulator = GraphSimulator(graph)
    result = simulator.simulate(scenario.inputs)
    if not result.success:
        matched, match_detail = _failure_matches(scenario, "simulation", result.issues)
        add_check("simulation", matched, match_detail)
        console.print(table)
        if scenario.description:
            console.print(f"[dim]{scenario.description}[/dim]")
        _print_scenario_outcome(scenario, matched)
        return ScenarioRun(
            name=scenario_name,
            passed=matched,
            result=result,
            issues=result.issues,
            expect_failure=scenario.expect_failure,
        )

    if scenario.expect_failure and scenario.expected_failure_stage == "simulation":
        add_check(
            "expected simulation failure",
            False,
            "simulation completed successfully",
        )
        console.print(table)
        if scenario.description:
            console.print(f"[dim]{scenario.description}[/dim]")
        _print_scenario_outcome(scenario, False)
        return ScenarioRun(
            name=scenario_name,
            passed=False,
            result=result,
            issues=[],
            expect_failure=scenario.expect_failure,
        )

    assertion_issues = _assertion_issues(result, scenario.expect)
    if assertion_issues:
        matched, match_detail = _failure_matches(scenario, "assertion", assertion_issues)
        if scenario.expect_failure:
            add_check("assertion", matched, match_detail)
        else:
            add_check("assertion", False, _format_issue_summary(assertion_issues))
        console.print(table)
        if scenario.description:
            console.print(f"[dim]{scenario.description}[/dim]")
        _print_scenario_outcome(scenario, matched)
        return ScenarioRun(
            name=scenario_name,
            passed=matched,
            result=result,
            issues=assertion_issues,
            expect_failure=scenario.expect_failure,
        )

    passed = not scenario.expect_failure
    add_check("success", True, f"success={result.success!r}")
    add_check("ended_at", True, f"ended_at={result.ended_at!r}")
    if scenario.expect.final_state:
        add_check("final_state", True, "all expected final_state keys matched")
    if scenario.expect.trace:
        add_check("trace", True, "trace matched exactly")
    if scenario.expect_failure:
        add_check("expected failure", False, "expected failure did not occur")
    console.print(table)
    if scenario.description:
        console.print(f"[dim]{scenario.description}[/dim]")
    _print_scenario_outcome(scenario, passed)
    return ScenarioRun(
        name=scenario_name,
        passed=passed,
        result=result,
        issues=[],
        expect_failure=scenario.expect_failure,
    )


def _print_coverage_summary(graph, runs: list[ScenarioRun]) -> None:
    passed_count = sum(1 for run_result in runs if run_result.passed)
    success_path_count = sum(
        1 for run_result in runs if run_result.passed and not run_result.expect_failure
    )
    debug_path_count = sum(
        1 for run_result in runs if run_result.passed and run_result.expect_failure
    )
    node_ids = {node.id for node in graph.nodes}
    edge_ids = {edge.id for edge in graph.edges}
    visited_nodes = {
        step.node_id
        for run_result in runs
        if run_result.result is not None
        for step in run_result.result.trace
        if step.node_id in node_ids
    }
    taken_edge_ids = {
        step.edge_id
        for run_result in runs
        if run_result.result is not None
        for step in run_result.result.trace
        if step.edge_id in edge_ids
    }
    terminal_states = sorted(
        {
            run_result.result.ended_at
            for run_result in runs
            if run_result.result is not None and run_result.result.ended_at in graph.terminal_nodes
        }
    )
    uncovered_nodes = sorted(node_ids - visited_nodes)
    uncovered_edges = [edge for edge in graph.edges if edge.id not in taken_edge_ids]

    table = Table(title="Coverage Summary", header_style="bold")
    table.add_column("Metric")
    table.add_column("Value")
    table.add_row(
        "scenarios",
        Text.assemble(
            (f"{passed_count}/{len(runs)} passed", "bold"),
            (f"  ({success_path_count} success, {debug_path_count} debug)", "dim"),
        ),
    )
    table.add_row("nodes covered", f"{len(visited_nodes)}/{len(node_ids)}")
    table.add_row("edges covered", f"{len(taken_edge_ids)}/{len(edge_ids)}")
    table.add_row("terminals reached", ", ".join(terminal_states) if terminal_states else "none")
    uncovered_nodes_value = ", ".join(uncovered_nodes) if uncovered_nodes else "none"
    table.add_row(
        "uncovered nodes",
        Text(uncovered_nodes_value, style="yellow" if uncovered_nodes else "green"),
    )
    uncovered_edges_value = (
        "\n".join(f"{edge.id}: {edge.source} -> {edge.target}" for edge in uncovered_edges)
        if uncovered_edges
        else "none"
    )
    table.add_row(
        "uncovered edges",
        Text(uncovered_edges_value, style="yellow" if uncovered_edges else "green"),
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

    runs = [
        _run_scenario(graph, name, scenarios_file.scenarios[name], scenario_file_path.parent)
        for name in names
    ]
    if all_scenarios:
        _print_coverage_summary(graph, runs)
    raise typer.Exit(code=0 if all(run_result.passed for run_result in runs) else 1)


if __name__ == '__main__':
    app()
