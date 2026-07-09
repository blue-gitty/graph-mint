import pytest

from graph_mint.scenarios import ScenarioLoadError, load_scenarios


VALID_SCENARIOS = """
scenarios:
  happy_path:
    graph: custom_graph.yaml
    description: "A reusable scenario expectation."
    inputs:
      ticket_type: bug
    expect_failure: true
    expected_failure_stage: assertion
    expected_issue_codes:
      - ASSERTION_FINAL_STATE_MISMATCH
    expect:
      success: true
      ended_at: END
      trace:
        - start
      final_state:
        final_status: done
"""


def _write(tmp_path, text):
    path = tmp_path / "scenarios.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_valid_scenario_file_loads(tmp_path):
    scenarios = load_scenarios(_write(tmp_path, VALID_SCENARIOS))
    scenario = scenarios.scenarios["happy_path"]
    expect = scenario.expect

    assert scenario.graph == "custom_graph.yaml"
    assert scenario.expect_failure is True
    assert scenario.expected_failure_stage == "assertion"
    assert scenario.expected_issue_codes == ["ASSERTION_FINAL_STATE_MISMATCH"]
    assert expect.success is True
    assert expect.ended_at == "END"
    assert expect.final_state == {"final_status": "done"}


def test_missing_scenario_file_raises_friendly_error(tmp_path):
    with pytest.raises(ScenarioLoadError) as exc:
        load_scenarios(tmp_path / "missing.yaml")

    assert exc.value.code == "FILE_NOT_FOUND"


def test_invalid_scenario_yaml_raises_friendly_error(tmp_path):
    path = _write(tmp_path, "scenarios:\n  bad: : :")

    with pytest.raises(ScenarioLoadError) as exc:
        load_scenarios(path)

    assert exc.value.code == "INVALID_YAML"


def test_invalid_scenario_shape_raises_friendly_error(tmp_path):
    path = _write(
        tmp_path,
        """
scenarios:
  happy_path:
    description: "No inputs"
    expect:
      success: true
""",
    )

    with pytest.raises(ScenarioLoadError) as exc:
        load_scenarios(path)

    assert exc.value.code == "SCHEMA_VALIDATION"


def test_invalid_scenario_name_raises_friendly_error(tmp_path):
    path = _write(
        tmp_path,
        """
scenarios:
  "bad name":
    description: "Names should be CLI-friendly"
    inputs: {}
""",
    )

    with pytest.raises(ScenarioLoadError) as exc:
        load_scenarios(path)

    assert exc.value.code == "INVALID_SCENARIO_NAME"
