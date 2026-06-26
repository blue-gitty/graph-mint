import pytest

from graph_mint.schemas import GraphLoadError, load_graph

VALID_GRAPH = """
version: "0.1"
graph_id: "tiny"
entry_point: "a"
state_schema:
  k:
    type: "string | null"
    default: null
nodes:
  - id: "a"
    kind: "transform"
    reads: []
    writes: ["k"]
    behavior:
      mode: "mock"
      mock_outputs:
        - label: "ok"
          state_updates:
            k: "v"
edges:
  - id: "e1"
    source: "a"
    target: "END"
    condition: "always"
    priority: 1
terminal_nodes:
  - "END"
"""


def _write(tmp_path, text):
    path = tmp_path / "graph.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_example_graph_loads():
    graph = load_graph("examples/data_pipeline_v1.yaml")
    assert graph.graph_id == "data_pipeline_v1"


def test_valid_inline_graph_loads(tmp_path):
    graph = load_graph(_write(tmp_path, VALID_GRAPH))
    assert graph.entry_point == "a"


def test_missing_file_raises_friendly_error(tmp_path):
    with pytest.raises(GraphLoadError) as exc:
        load_graph(tmp_path / "does_not_exist.yaml")
    assert exc.value.code == "FILE_NOT_FOUND"


def test_malformed_yaml_raises_friendly_error(tmp_path):
    path = _write(tmp_path, "version: '0.1'\n  bad: : :")
    with pytest.raises(GraphLoadError) as exc:
        load_graph(path)
    assert exc.value.code == "INVALID_YAML"


def test_extra_field_is_rejected(tmp_path):
    bad = VALID_GRAPH + "\nunexpected_top_level: true\n"
    path = _write(tmp_path, bad)
    with pytest.raises(GraphLoadError) as exc:
        load_graph(path)
    assert exc.value.code == "SCHEMA_VALIDATION"


def test_extra_nested_field_is_rejected(tmp_path):
    bad = VALID_GRAPH.replace(
        '    type: "string | null"\n    default: null',
        '    type: "string | null"\n    default: null\n    bogus: 1',
    )
    path = _write(tmp_path, bad)
    with pytest.raises(GraphLoadError) as exc:
        load_graph(path)
    assert exc.value.code == "SCHEMA_VALIDATION"
