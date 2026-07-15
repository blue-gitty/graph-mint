"""Phase 2a: trace-level contract evaluation (disprover core)."""

from graph_mint.contract_evaluator import ContractEvaluator
from graph_mint.contracts import load_contracts
from graph_mint.schemas import load_graph
from graph_mint.simulator import GraphSimulator

GRAPH = "examples/github_issue_triage/graph.yaml"
CONTRACTS = "examples/github_issue_triage/contracts.yaml"

FEATURE_COMPLETE_INPUTS = {
    "issue_text": "Add scheduled dark mode for teams that run displays overnight",
    "ticket_type": "feature_request",
    "has_use_case": True,
}

BUG_COMPLETE_INPUTS = {
    "issue_text": "Crash when opening settings with config v2",
    "ticket_type": "bug",
    "has_repro": True,
    "has_expected_vs_actual": True,
}

UNCLEAR_INPUTS = {
    "issue_text": "something broke maybe?",
    "ticket_type": "unknown",
}


def _evaluate(inputs: dict):
    graph = load_graph(GRAPH)
    contract = load_contracts(CONTRACTS)
    result = GraphSimulator(graph).simulate(inputs)
    violations = ContractEvaluator().evaluate_result(contract, result, inputs=inputs)
    return result, violations


def test_feature_complete_violates_final_status_invariant():
    result, violations = _evaluate(FEATURE_COMPLETE_INPUTS)

    assert result.success is True
    assert result.ended_at == "END"
    assert result.final_state["final_status"] is None

    final_status_violations = [
        v for v in violations if v.contract_id == "successful_paths_have_final_status"
    ]
    assert len(final_status_violations) == 1
    violation = final_status_violations[0]
    assert violation.code == "INVARIANT_VIOLATION"
    assert violation.stage == "contract"
    assert violation.state_key == "final_status"
    assert violation.trace == [
        "ticket_intake",
        "classify_ticket",
        "apply_feature_label",
    ]
    assert violation.inputs == FEATURE_COMPLETE_INPUTS
    assert violation.suggestion is not None


def test_scenario_suite_passes_but_contract_flags_unsafe_feature_path():
    """Value demo: scenario expects null final_status; workflow law rejects it."""
    graph = load_graph(GRAPH)
    contract = load_contracts(CONTRACTS)
    result = GraphSimulator(graph).simulate(FEATURE_COMPLETE_INPUTS)

    # Scenario suite accepts this run today.
    assert result.success is True
    assert result.final_state["final_status"] is None

    violations = ContractEvaluator().evaluate_result(contract, result, inputs=FEATURE_COMPLETE_INPUTS)
    assert any(v.contract_id == "successful_paths_have_final_status" for v in violations)


def test_bug_complete_satisfies_bug_policies():
    _, violations = _evaluate(BUG_COMPLETE_INPUTS)

    policy_ids = {v.contract_id for v in violations}
    assert "bug_terminal_path_shape" not in policy_ids
    assert "bug_finalize_requires_gate" not in policy_ids
    assert "bug_end_has_bug_label" not in policy_ids
    assert "no_path_bypasses_classification" not in policy_ids


def test_unclear_needs_clarification_satisfies_unknown_invariant():
    _, violations = _evaluate(UNCLEAR_INPUTS)

    assert not any(v.contract_id == "unknown_ends_needs_clarification" for v in violations)
    assert not any(v.contract_id == "unknown_branch_asks_clarification" for v in violations)


def test_feature_complete_flags_missing_scope_gate():
    _, violations = _evaluate(FEATURE_COMPLETE_INPUTS)

    gate_violations = [v for v in violations if v.contract_id == "feature_requires_scope_gate"]
    assert len(gate_violations) == 1
    assert gate_violations[0].code == "GATE_VIOLATION"
    assert gate_violations[0].stage == "contract"
    assert gate_violations[0].node_id == "check_feature_scope"
