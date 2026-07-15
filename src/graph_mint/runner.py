from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .issues import Issue
from .scenarios import FailureStage, ScenarioExpectation, ScenarioFile, ScenarioSpec
from .simulator import GraphSimulator, SimulationResult
from .types import EdgeSpec, GraphSpec
from .validator import GraphValidator, ValidationReport


@dataclass
class ScenarioCheck:
    name: str
    passed: bool
    detail: str


@dataclass
class ScenarioRunReport:
    name: str
    description: str
    passed: bool
    expect_failure: bool
    checks: list[ScenarioCheck] = field(default_factory=list)
    result: SimulationResult | None = None
    issues: list[Issue] = field(default_factory=list)


@dataclass
class CoverageReport:
    passed_count: int
    scenario_count: int
    success_path_count: int
    debug_path_count: int
    visited_nodes: set[str]
    node_count: int
    taken_edge_ids: set[str]
    edge_count: int
    terminal_states: list[str]
    uncovered_nodes: list[str]
    uncovered_edges: list[EdgeSpec]


@dataclass
class ScenarioSuiteReport:
    runs: list[ScenarioRunReport]
    coverage: CoverageReport | None = None

    @property
    def ok(self) -> bool:
        return all(run.passed for run in self.runs)


def format_issue_summary(issues: list[Issue]) -> str:
    return "\n".join(f"{issue.code}: {issue.message}" for issue in issues)


def validate_graph(graph: GraphSpec) -> ValidationReport:
    return GraphValidator().validate(graph)


def simulate_graph(graph: GraphSpec, inputs: dict[str, object] | None = None) -> SimulationResult:
    return GraphSimulator(graph).simulate(inputs)


def run_scenario(
    base_graph: GraphSpec,
    scenario_name: str,
    scenario: ScenarioSpec,
    scenarios_dir: Path,
) -> ScenarioRunReport:
    graph = _scenario_graph(base_graph, scenario, scenarios_dir)
    report = validate_graph(graph)
    checks: list[ScenarioCheck] = []

    def add_check(name: str, ok: bool, detail: str) -> None:
        checks.append(ScenarioCheck(name=name, passed=ok, detail=detail))

    if not report.ok:
        issues = [issue for issue in report.issues if issue.level == "error"]
        matched, match_detail = _failure_matches(scenario, "validation", issues)
        add_check("validation", matched, match_detail)
        return ScenarioRunReport(
            name=scenario_name,
            description=scenario.description,
            passed=matched,
            result=None,
            issues=issues,
            checks=checks,
            expect_failure=scenario.expect_failure,
        )

    add_check("validation", True, "graph validates without errors")
    if scenario.expect_failure and scenario.expected_failure_stage == "validation":
        add_check("expected validation failure", False, "validation completed without errors")
        return ScenarioRunReport(
            name=scenario_name,
            description=scenario.description,
            passed=False,
            result=None,
            issues=[],
            checks=checks,
            expect_failure=scenario.expect_failure,
        )

    result = simulate_graph(graph, scenario.inputs)
    if not result.success:
        matched, match_detail = _failure_matches(scenario, "simulation", result.issues)
        add_check("simulation", matched, match_detail)
        return ScenarioRunReport(
            name=scenario_name,
            description=scenario.description,
            passed=matched,
            result=result,
            issues=result.issues,
            checks=checks,
            expect_failure=scenario.expect_failure,
        )

    if scenario.expect_failure and scenario.expected_failure_stage == "simulation":
        add_check("expected simulation failure", False, "simulation completed successfully")
        return ScenarioRunReport(
            name=scenario_name,
            description=scenario.description,
            passed=False,
            result=result,
            issues=[],
            checks=checks,
            expect_failure=scenario.expect_failure,
        )

    assertion_issues = _assertion_issues(result, scenario.expect)
    if assertion_issues:
        matched, match_detail = _failure_matches(scenario, "assertion", assertion_issues)
        if scenario.expect_failure:
            add_check("assertion", matched, match_detail)
        else:
            add_check("assertion", False, format_issue_summary(assertion_issues))
        return ScenarioRunReport(
            name=scenario_name,
            description=scenario.description,
            passed=matched,
            result=result,
            issues=assertion_issues,
            checks=checks,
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
    return ScenarioRunReport(
        name=scenario_name,
        description=scenario.description,
        passed=passed,
        result=result,
        issues=[],
        checks=checks,
        expect_failure=scenario.expect_failure,
    )


def run_scenarios(
    graph: GraphSpec,
    scenarios_file: ScenarioFile,
    names: list[str],
    scenarios_dir: Path,
) -> ScenarioSuiteReport:
    runs = [run_scenario(graph, name, scenarios_file.scenarios[name], scenarios_dir) for name in names]
    coverage = build_coverage_report(graph, runs) if len(names) > 1 else None
    return ScenarioSuiteReport(runs=runs, coverage=coverage)


def build_coverage_report(graph: GraphSpec, runs: list[ScenarioRunReport]) -> CoverageReport:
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
    return CoverageReport(
        passed_count=passed_count,
        scenario_count=len(runs),
        success_path_count=success_path_count,
        debug_path_count=debug_path_count,
        visited_nodes=visited_nodes,
        node_count=len(node_ids),
        taken_edge_ids=taken_edge_ids,
        edge_count=len(edge_ids),
        terminal_states=terminal_states,
        uncovered_nodes=uncovered_nodes,
        uncovered_edges=uncovered_edges,
    )


def _failure_matches(
    scenario: ScenarioSpec,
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
        return False, f"expected codes {sorted(expected_codes)}, got {sorted(actual_codes)}"
    return True, format_issue_summary(issues)


def _assertion_issues(result: SimulationResult, expect: ScenarioExpectation) -> list[Issue]:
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

    if expect.trace and trace_nodes != expect.trace:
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


def _scenario_graph(base_graph: GraphSpec, scenario: ScenarioSpec, scenarios_dir: Path) -> GraphSpec:
    if scenario.graph is None:
        return base_graph
    graph_path = Path(scenario.graph)
    if not graph_path.is_absolute():
        graph_path = scenarios_dir / graph_path
    from .schemas import load_graph

    return load_graph(str(graph_path))
