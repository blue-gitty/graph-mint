import pytest

from graph_mint.contracts import (
    ContractLoadError,
    default_contracts_path,
    load_contracts,
    validate_contract_references,
)
from graph_mint.schemas import load_graph

VALID_CONTRACT = """
version: "0.1"
contract_id: "tiny_contract"
graph_id: "tiny"
invariants:
  - id: terminal_has_status
    scope: terminal
    description: Terminal paths must set final status.
    when:
      - key: ended_at
        op: equals
        value: END
    assert:
      - key: final_status
        op: not_null
node_contracts:
  a:
    role: transform
    must_write:
      k: v
path_policies:
  - id: must_end
    description: Paths must reach END.
    when:
      ends_at: END
    must_visit:
      - a
gate_requirements:
  - id: gate_before_end
    description: Node a must run before END.
    gate_node: a
    required_before:
      - END
    proves:
      - key: k
        op: not_null
"""

VALID_GRAPH = """
version: "0.1"
graph_id: "tiny"
entry_point: "a"
state_schema:
  k:
    type: "string | null"
    default: null
  final_status:
    type: "string | null"
    default: null
nodes:
  - id: "a"
    kind: "transform"
    reads: []
    writes: ["k", "final_status"]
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


def _write_contract(tmp_path, text):
    path = tmp_path / "contracts.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _write_graph(tmp_path, text):
    path = tmp_path / "graph.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_contract_file_loads(tmp_path):
    contract = load_contracts(_write_contract(tmp_path, VALID_CONTRACT))

    assert contract.contract_id == "tiny_contract"
    assert contract.graph_id == "tiny"
    assert len(contract.invariants) == 1
    assert contract.invariants[0].assertions[0].key == "final_status"
    assert contract.node_contracts["a"].role == "transform"
    assert contract.path_policies[0].must_visit == ["a"]


def test_github_triage_contract_loads():
    contract = load_contracts("examples/github_issue_triage/contracts.yaml")

    assert contract.contract_id == "github_issue_triage_contract"
    assert contract.node_contracts["apply_bug_label"].must_write == {"applied_label": "bug"}
    assert contract.path_policies[1].must_visit_one_of == [
        "ask_for_missing_bug_info",
        "finalize_triaged_bug",
    ]


def test_default_contracts_path_for_graph_yaml(tmp_path):
    graph_path = tmp_path / "github_issue_triage" / "graph.yaml"
    graph_path.parent.mkdir(parents=True)
    graph_path.write_text("version: '0.1'\n", encoding="utf-8")

    assert default_contracts_path(graph_path) == graph_path.with_name("contracts.yaml")


def test_default_contracts_path_for_named_graph(tmp_path):
    graph_path = tmp_path / "data_pipeline_v1.yaml"

    assert default_contracts_path(graph_path) == tmp_path / "data_pipeline_v1_contracts.yaml"


def test_missing_contract_file_raises_friendly_error(tmp_path):
    with pytest.raises(ContractLoadError) as exc:
        load_contracts(tmp_path / "missing.yaml")

    assert exc.value.code == "FILE_NOT_FOUND"


def test_invalid_contract_yaml_raises_friendly_error(tmp_path):
    path = _write_contract(tmp_path, "version: '0.1'\n  bad: : :")

    with pytest.raises(ContractLoadError) as exc:
        load_contracts(path)

    assert exc.value.code == "INVALID_YAML"


def test_invalid_contract_shape_raises_friendly_error(tmp_path):
    path = _write_contract(
        tmp_path,
        """
version: "0.1"
contract_id: "bad"
graph_id: "tiny"
invariants:
  - id: missing_scope
    description: "scope is required"
    when: []
    assert: []
""",
    )

    with pytest.raises(ContractLoadError) as exc:
        load_contracts(path)

    assert exc.value.code == "SCHEMA_VALIDATION"


def test_extra_contract_field_is_rejected(tmp_path):
    path = _write_contract(tmp_path, VALID_CONTRACT + "\nunexpected_top_level: true\n")

    with pytest.raises(ContractLoadError) as exc:
        load_contracts(path)

    assert exc.value.code == "SCHEMA_VALIDATION"


def test_valid_contract_references_pass(tmp_path):
    graph = load_graph(_write_graph(tmp_path, VALID_GRAPH))
    contract = load_contracts(_write_contract(tmp_path, VALID_CONTRACT))

    report = validate_contract_references(graph, contract)

    assert report.ok
    assert report.errors == []


def test_unknown_node_reference_fails(tmp_path):
    graph = load_graph(_write_graph(tmp_path, VALID_GRAPH))
    contract = load_contracts(
        _write_contract(
            tmp_path,
            VALID_CONTRACT.replace("must_visit:\n      - a", "must_visit:\n      - missing_node"),
        )
    )

    report = validate_contract_references(graph, contract)

    assert not report.ok
    assert any(issue.code == "UNKNOWN_NODE_REF" for issue in report.issues)
    assert any("missing_node" in issue.message for issue in report.issues)


def test_unknown_state_key_reference_fails(tmp_path):
    graph = load_graph(_write_graph(tmp_path, VALID_GRAPH))
    contract = load_contracts(
        _write_contract(
            tmp_path,
            VALID_CONTRACT.replace("key: k", "key: missing_state_key"),
        )
    )

    report = validate_contract_references(graph, contract)

    assert not report.ok
    assert any(issue.code == "UNKNOWN_STATE_KEY" for issue in report.issues)
    assert any("missing_state_key" in issue.message for issue in report.issues)


def test_unknown_node_contract_key_fails(tmp_path):
    graph = load_graph(_write_graph(tmp_path, VALID_GRAPH))
    contract = load_contracts(
        _write_contract(
            tmp_path,
            VALID_CONTRACT.replace("node_contracts:\n  a:", "node_contracts:\n  ghost:"),
        )
    )

    report = validate_contract_references(graph, contract)

    assert not report.ok
    assert any(issue.code == "UNKNOWN_NODE_REF" and issue.node_id == "ghost" for issue in report.issues)


def test_github_triage_contract_flags_missing_gate_node():
    graph = load_graph("examples/github_issue_triage/graph.yaml")
    contract = load_contracts("examples/github_issue_triage/contracts.yaml")

    report = validate_contract_references(graph, contract)

    assert not report.ok
    missing_gate = report.by_code("UNKNOWN_NODE_REF")
    assert any(issue.node_id == "check_feature_scope" for issue in missing_gate)
