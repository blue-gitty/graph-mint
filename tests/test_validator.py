from graph_mint.schemas import load_graph
from graph_mint.types import GraphSpec
from graph_mint.validator import GraphValidator


def _assert_path_witness(spec: GraphSpec, details: dict):
    assert details["witness_type"] == "path"
    assert isinstance(details["path_nodes"], list)
    assert isinstance(details["path_edges"], list)
    assert details["path_nodes"]
    assert len(details["path_edges"]) == len(details["path_nodes"]) - 1

    edge_by_id = {edge.id: edge for edge in spec.edges}
    for i, edge_id in enumerate(details["path_edges"]):
        edge = edge_by_id[edge_id]
        assert edge.source == details["path_nodes"][i]
        assert edge.target == details["path_nodes"][i + 1]


def _mock_node(node_id, reads=None, writes=None):
    return {
        "id": node_id,
        "kind": "transform",
        "reads": reads or [],
        "writes": writes or [],
        "behavior": {
            "mode": "mock",
            "mock_outputs": [{"label": "ok", "state_updates": {}}],
        },
    }


def test_example_graph_validates():
    graph = load_graph("examples/data_pipeline_v1.yaml")
    report = GraphValidator().validate(graph)
    assert report.ok


def test_read_before_write_warning():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "rbw",
            "entry_point": "a",
            "state_schema": {
                "needed": {"type": "string | null", "default": None},
            },
            "nodes": [_mock_node("a", reads=["needed"])],
            "edges": [
                {"id": "e1", "source": "a", "target": "END", "condition": "always"},
            ],
            "terminal_nodes": ["END"],
        }
    )
    report = GraphValidator().validate(spec)
    issues = report.by_code("READ_BEFORE_WRITE", level="warning")
    assert len(issues) == 1
    assert issues[0].node_id == "a"
    assert issues[0].state_key == "needed"


def test_read_before_write_not_flagged_when_written_upstream():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "rbw_ok",
            "entry_point": "a",
            "state_schema": {
                "needed": {"type": "string | null", "default": None},
            },
            "nodes": [
                _mock_node("a", writes=["needed"]),
                _mock_node("b", reads=["needed"]),
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "b", "condition": "always"},
                {"id": "e2", "source": "b", "target": "END", "condition": "always"},
            ],
            "terminal_nodes": ["END"],
        }
    )
    report = GraphValidator().validate(spec)
    assert not report.by_code("READ_BEFORE_WRITE")


def _cycle_spec(allow_cycles):
    return GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "cyclic",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [_mock_node("a"), _mock_node("b")],
            "edges": [
                {"id": "e1", "source": "a", "target": "b", "condition": "always", "priority": 1},
                {"id": "e2", "source": "b", "target": "a", "condition": "always", "priority": 1},
                {"id": "e3", "source": "b", "target": "END", "condition": "always", "priority": 2},
            ],
            "terminal_nodes": ["END"],
            "execution": {"allow_cycles": allow_cycles},
        }
    )


def test_cycle_detection_errors_when_disallowed():
    report = GraphValidator().validate(_cycle_spec(allow_cycles=False))
    assert not report.ok
    issues = report.by_code("CYCLE_DETECTED", level="error")
    assert len(issues) == 1
    assert {"a", "b"} == set(issues[0].details["nodes"])


def test_cycle_detection_warns_when_allowed():
    report = GraphValidator().validate(_cycle_spec(allow_cycles=True))
    assert not report.by_code("CYCLE_DETECTED", level="error")
    issues = report.by_code("CYCLE_DETECTED", level="warning")
    assert len(issues) == 1


def test_priority_ambiguity_error():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "ambiguous",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [_mock_node("a")],
            "edges": [
                {"id": "e1", "source": "a", "target": "END", "condition": "always", "priority": 1},
                {"id": "e2", "source": "a", "target": "END", "condition": "always", "priority": 1},
            ],
            "terminal_nodes": ["END"],
        }
    )
    report = GraphValidator().validate(spec)
    issues = report.by_code("PRIORITY_AMBIGUITY", level="error")
    assert len(issues) == 1
    assert issues[0].node_id == "a"
    assert issues[0].stage == "validation"


def test_terminal_nodes_empty_error():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "no_terminals",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [_mock_node("a")],
            "edges": [],
            "terminal_nodes": [],
        }
    )
    report = GraphValidator().validate(spec)
    issues = report.by_code("TERMINAL_NODES_EMPTY", level="error")
    assert len(issues) == 1


def test_terminal_node_cannot_have_outgoing_edges():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "bad_terminal",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [
                {**_mock_node("a"), "normalized_kind": "entry"},
                {**_mock_node("t"), "normalized_kind": "exit"},
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "t", "condition": "always", "priority": 1},
                {"id": "e2", "source": "t", "target": "a", "condition": "always", "priority": 1},
            ],
            "terminal_nodes": ["t"],
            "execution": {"allow_cycles": True},
        }
    )
    report = GraphValidator().validate(spec)
    issues = report.by_code("TERMINAL_HAS_OUTGOING_EDGES", level="error")
    assert len(issues) == 1
    assert issues[0].node_id == "t"


def test_dead_end_includes_normalized_witness_path():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "dead_end_witness",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [
                {**_mock_node("a"), "normalized_kind": "entry"},
                _mock_node("b"),
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "b", "condition": "always", "priority": 1},
            ],
            "terminal_nodes": ["END"],
        }
    )

    report = GraphValidator().validate(spec)
    issues = [issue for issue in report.by_code("DEAD_END", level="error") if issue.node_id == "b"]
    assert len(issues) == 1

    details = issues[0].details
    assert details["entry_node"] == "a"
    assert details["stuck_node"] == "b"
    _assert_path_witness(spec, details)
    assert details["path_nodes"] == ["a", "b"]
    assert details["path_edges"] == ["e1"]


def test_no_exit_path_includes_normalized_witness_path():
    spec = GraphSpec.model_validate(
        {
            "version": "0.1",
            "graph_id": "no_exit_witness",
            "entry_point": "a",
            "state_schema": {},
            "nodes": [
                {**_mock_node("a"), "normalized_kind": "entry"},
                _mock_node("b"),
                _mock_node("c"),
            ],
            "edges": [
                {"id": "e1", "source": "a", "target": "b", "condition": "always", "priority": 1},
                {"id": "e2", "source": "b", "target": "c", "condition": "always", "priority": 1},
                {"id": "e3", "source": "c", "target": "b", "condition": "always", "priority": 2},
            ],
            "terminal_nodes": ["END"],
            "execution": {"allow_cycles": True},
        }
    )

    report = GraphValidator().validate(spec)
    issues = [issue for issue in report.by_code("NO_EXIT_PATH", level="error") if issue.node_id == "c"]
    assert len(issues) == 1

    details = issues[0].details
    assert details["entry_node"] == "a"
    assert details["target_node"] == "c"
    _assert_path_witness(spec, details)
    assert details["path_nodes"] == ["a", "b", "c"]
    assert details["path_edges"] == ["e1", "e2"]
