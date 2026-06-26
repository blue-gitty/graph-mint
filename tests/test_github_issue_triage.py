import pytest

from graph_mint.schemas import load_graph
from graph_mint.scenarios import coerce_inputs, load_scenarios
from graph_mint.simulator import GraphSimulator
from graph_mint.validator import GraphValidator

GRAPH = "examples/github_issue_triage/graph.yaml"
SCENARIOS = "examples/github_issue_triage/scenarios.yaml"


def test_github_issue_triage_validates():
    graph = load_graph(GRAPH)
    report = GraphValidator().validate(graph)
    assert report.ok


@pytest.mark.parametrize(
    "scenario_name",
    [
        "bug_missing_repro",
            "bug_complete",
        "feature_needs_scope",
            "feature_complete",
        "question_how_to",
        "unclear_needs_clarification",
    ],
)
def test_github_issue_triage_scenario(scenario_name):
    graph = load_graph(GRAPH)
    scenarios = load_scenarios(SCENARIOS)
    scenario = scenarios.scenarios[scenario_name]
    result = GraphSimulator(graph).simulate(scenario.inputs)
    expect = scenario.expect

    assert result.success is (True if expect.success is None else expect.success)
    assert result.ended_at == ("END" if expect.ended_at is None else expect.ended_at)
    if expect.trace:
        assert [step.node_id for step in result.trace] == expect.trace
    for key, expected_value in expect.final_state.items():
        assert result.final_state[key] == expected_value


def test_github_issue_triage_coerces_cli_style_boolean_inputs():
    graph = load_graph(GRAPH)
    raw_inputs = {
        "issue_text": "App crashes when uploading PNG",
        "ticket_type": "bug",
        "has_repro": "false",
        "has_expected_vs_actual": "false",
    }
    inputs = coerce_inputs(graph, raw_inputs)

    assert inputs["has_repro"] is False
    assert inputs["has_expected_vs_actual"] is False

    result = GraphSimulator(graph).simulate(raw_inputs)
    assert result.success is True
    assert result.final_state["final_status"] == "waiting_for_user"
