import pytest

from graph_mint.schemas import load_graph
from graph_mint.simulator import GraphSimulator
from graph_mint.types import GraphSpec


def test_example_graph_simulates():
    graph = load_graph("examples/data_pipeline_v1.yaml")
    result = GraphSimulator(graph).simulate({"raw_data": "sample"})
    assert result.success is True
    assert result.final_state["final_result"] == "final_output_string"


def test_example_trace_is_exact():
    graph = load_graph("examples/data_pipeline_v1.yaml")
    result = GraphSimulator(graph).simulate({"raw_data": "sample"})
    trace_nodes = [step.node_id for step in result.trace]
    assert trace_nodes == [
        "data_validation_node",
        "process_data_node",
        "post_processing_node",
    ]
    assert result.ended_at == "END"
    assert result.trace[-1].next_node == "END"


def test_failure_branch_ends_at_terminal_immediately():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "failure_branch",
            "entry_point": "validate",
            "state_schema": {
                "raw_data": {"type": "string | null", "default": None, "required_at_start": True},
                "validation_status": {"type": "boolean | null", "default": None},
            },
            "nodes": [
                {
                    "id": "validate",
                    "kind": "validation",
                    "reads": ["raw_data"],
                    "writes": ["validation_status"],
                    "behavior": {
                        "mode": "mock",
                        "mock_outputs": [
                            {
                                "label": "failure",
                                "state_updates": {"validation_status": False},
                            }
                        ],
                    },
                },
                {
                    "id": "process",
                    "kind": "transform",
                    "reads": ["validation_status"],
                    "writes": [],
                    "behavior": {
                        "mode": "mock",
                        "mock_outputs": [{"label": "ok", "state_updates": {}}],
                    },
                },
            ],
            "edges": [
                {
                    "id": "success",
                    "source": "validate",
                    "target": "process",
                    "condition": "state.validation_status == true",
                    "priority": 1,
                },
                {
                    "id": "failure",
                    "source": "validate",
                    "target": "END",
                    "condition": "state.validation_status == false",
                    "priority": 2,
                },
            ],
            "terminal_nodes": ["END"],
        }
    )
    result = GraphSimulator(spec).simulate({"raw_data": "bad"})
    assert result.success is True
    assert result.ended_at == "END"
    assert [step.node_id for step in result.trace] == ["validate"]
    assert result.trace[0].next_node == "END"
    assert "processed_data" not in result.final_state


def test_no_edge_match_returns_structured_failure_when_policy_is_error():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "no_match_error",
            "entry_point": "process",
            "state_schema": {
                "processed_data": {"type": "string | null", "default": None},
            },
            "nodes": [
                {
                    "id": "process",
                    "kind": "transform",
                    "reads": [],
                    "writes": ["processed_data"],
                    "behavior": {
                        "mode": "mock",
                        "mock_outputs": [
                            {"label": "empty", "state_updates": {"processed_data": None}}
                        ],
                    },
                }
            ],
            "edges": [
                {
                    "id": "needs_value",
                    "source": "process",
                    "target": "END",
                    "condition": "state.processed_data != null",
                    "priority": 1,
                }
            ],
            "terminal_nodes": ["END"],
            "execution": {"on_no_edge_match": "error"},
        }
    )
    result = GraphSimulator(spec).simulate()
    assert result.success is False
    assert result.ended_at == "NO_EDGE_MATCH"
    assert [issue.code for issue in result.issues] == ["SIMULATION_NO_EDGE_MATCH"]
    assert result.issues[0].node_id == "process"


def test_no_edge_match_ends_when_policy_is_end():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "no_match_end",
            "entry_point": "process",
            "state_schema": {
                "processed_data": {"type": "string | null", "default": None},
            },
            "nodes": [
                {
                    "id": "process",
                    "kind": "transform",
                    "reads": [],
                    "writes": ["processed_data"],
                    "behavior": {
                        "mode": "mock",
                        "mock_outputs": [
                            {"label": "empty", "state_updates": {"processed_data": None}}
                        ],
                    },
                }
            ],
            "edges": [
                {
                    "id": "needs_value",
                    "source": "process",
                    "target": "END",
                    "condition": "state.processed_data != null",
                    "priority": 1,
                }
            ],
            "terminal_nodes": ["END"],
            "execution": {"on_no_edge_match": "end"},
        }
    )
    result = GraphSimulator(spec).simulate()
    assert result.success is False
    assert result.ended_at == "NO_EDGE_MATCH"
    assert [step.node_id for step in result.trace] == ["process"]
    assert result.trace[0].next_node is None
    assert [issue.code for issue in result.issues] == ["SIMULATION_NO_EDGE_MATCH"]


def test_max_steps_terminates_when_cyclic_and_unbounded():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "cyclic_unbounded",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [
                {
                    "id": "a",
                    "kind": "transform",
                    "reads": [],
                    "writes": [],
                    "behavior": {
                        "mode": "mock",
                        "mock_outputs": [{"label": "loop", "state_updates": {}}],
                    },
                },
                {
                    "id": "b",
                    "kind": "transform",
                    "reads": [],
                    "writes": [],
                    "behavior": {
                        "mode": "mock",
                        "mock_outputs": [{"label": "loop", "state_updates": {}}],
                    },
                },
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "b", "condition": "always", "priority": 1},
                {"id": "e2", "source": "b", "target": "a", "condition": "always", "priority": 1},
            ],
            "terminal_nodes": ["END"],
            "execution": {"allow_cycles": True, "max_steps": 3},
        }
    )
    result = GraphSimulator(spec).simulate()
    assert result.success is False
    assert result.ended_at == "MAX_STEPS"
    assert len(result.trace) == 3
    assert [step.node_id for step in result.trace] == ["a", "b", "a"]
    assert [issue.code for issue in result.issues] == ["SIMULATION_MAX_STEPS"]
