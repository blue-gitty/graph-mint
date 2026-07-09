from typer.testing import CliRunner

from graph_mint.cli import app

runner = CliRunner()


def test_validate_example_graph():
    result = runner.invoke(app, ["validate", "examples/data_pipeline_v1.yaml"])
    assert result.exit_code == 0
    assert "data_pipeline_v1" in result.output
    assert "REQUIRED_AT_START" in result.output
    assert " error " not in result.output.lower()


def test_simulate_example_graph():
    result = runner.invoke(
        app,
        ["simulate", "examples/data_pipeline_v1.yaml", "--input", "raw_data=sample"],
    )
    assert result.exit_code == 0
    assert "final_output_string" in result.output
    assert "data_validation_node" in result.output


def test_validate_missing_file_exits_nonzero():
    result = runner.invoke(app, ["validate", "examples/does_not_exist.yaml"])
    assert result.exit_code == 1
    assert "FILE_NOT_FOUND" not in result.output
    assert "not found" in result.output.lower()


def test_run_all_prints_coverage_summary():
    result = runner.invoke(app, ["run", "examples/github_issue_triage/graph.yaml", "--all"])

    assert result.exit_code == 0
    assert "Coverage Summary" in result.output
    assert "scenarios" in result.output
    assert "12/12 passed" in result.output
    assert "nodes covered" in result.output
    assert "edges covered" in result.output
    assert "terminals reached" in result.output
    assert "uncovered nodes" in result.output
    assert "uncovered edges" in result.output


def test_run_expected_validation_failure_passes():
    result = runner.invoke(
        app,
        [
            "run",
            "examples/github_issue_triage/graph.yaml",
            "--scenario",
            "ambiguous_edges",
        ],
    )

    assert result.exit_code == 0
    assert "PRIORITY_AMBIGUITY" in result.output


def test_run_expected_simulation_failure_passes():
    result = runner.invoke(
        app,
        [
            "run",
            "examples/github_issue_triage/graph.yaml",
            "--scenario",
            "no_edge_match_bug_fields",
        ],
    )

    assert result.exit_code == 0
    assert "SIMULATION_NO_EDGE_MATCH" in result.output


def test_run_expected_assertion_failure_passes():
    result = runner.invoke(
        app,
        [
            "run",
            "examples/github_issue_triage/graph.yaml",
            "--scenario",
            "wrong_expected_label",
        ],
    )

    assert result.exit_code == 0
    assert "ASSERTION_FINAL_STATE_MISMATCH" in result.output
