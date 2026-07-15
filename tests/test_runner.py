from pathlib import Path

from graph_mint.runner import run_scenario, run_scenarios
from graph_mint.schemas import load_graph
from graph_mint.scenarios import load_scenarios


GRAPH = "examples/github_issue_triage/graph.yaml"
SCENARIOS = "examples/github_issue_triage/scenarios.yaml"


def test_run_scenario_returns_structured_assertion_failure():
    graph = load_graph(GRAPH)
    scenarios = load_scenarios(SCENARIOS)

    run = run_scenario(
        graph,
        "wrong_expected_label",
        scenarios.scenarios["wrong_expected_label"],
        Path(SCENARIOS).parent,
    )

    assert run.passed is True
    assert [issue.code for issue in run.issues] == ["ASSERTION_FINAL_STATE_MISMATCH"]
    assert [check.name for check in run.checks] == ["validation", "assertion"]


def test_run_scenarios_builds_coverage_without_cli():
    graph = load_graph(GRAPH)
    scenarios = load_scenarios(SCENARIOS)
    names = sorted(scenarios.scenarios.keys())

    suite = run_scenarios(graph, scenarios, names, Path(SCENARIOS).parent)

    assert suite.ok is True
    assert suite.coverage is not None
    assert suite.coverage.passed_count == len(names)
    assert suite.coverage.success_path_count == 6
    assert suite.coverage.debug_path_count == 6
