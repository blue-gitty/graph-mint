from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ScenarioLoadError(Exception):
    """Raised when a scenario file cannot be read or fails validation."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


FailureStage = Literal["validation", "simulation", "assertion"]


class ScenarioExpectation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    success: bool | None = None
    ended_at: str | None = None
    trace: list[str] = Field(default_factory=list)
    final_state: dict[str, Any] = Field(default_factory=dict)


class ScenarioSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    graph: str | None = None
    description: str
    inputs: dict[str, Any]
    expect_failure: bool = False
    expected_failure_stage: FailureStage | None = None
    expected_issue_codes: list[str] = Field(default_factory=list)
    expect: ScenarioExpectation = Field(default_factory=ScenarioExpectation)


class ScenarioFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenarios: dict[str, ScenarioSpec]


def default_scenarios_path(graph_path: str | Path) -> Path:
    path = Path(graph_path)
    if path.name == "graph.yaml":
        return path.with_name("scenarios.yaml")
    return path.with_name(f"{path.stem}_scenarios.yaml")


def load_scenarios(path: str | Path) -> ScenarioFile:
    file_path = Path(path)
    if not file_path.exists():
        raise ScenarioLoadError(f"Scenario file not found: {file_path}", code="FILE_NOT_FOUND")

    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ScenarioLoadError(
            f"Could not read scenario file '{file_path}': {exc}",
            code="READ_ERROR",
        ) from exc

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ScenarioLoadError(
            f"Invalid YAML in scenario file '{file_path}': {exc}",
            code="INVALID_YAML",
        ) from exc

    if data is None:
        raise ScenarioLoadError(f"Scenario file '{file_path}' is empty", code="EMPTY_FILE")
    if not isinstance(data, dict):
        raise ScenarioLoadError(
            f"Scenario file '{file_path}' must be a mapping at the top level, got {type(data).__name__}",
            code="INVALID_TOP_LEVEL",
        )

    try:
        scenarios = ScenarioFile.model_validate(data)
    except ValidationError as exc:
        raise ScenarioLoadError(
            _format_validation_error(file_path, exc),
            code="SCHEMA_VALIDATION",
        ) from exc

    _validate_scenario_names(file_path, scenarios)
    return scenarios


def _format_validation_error(file_path: Path, exc: ValidationError) -> str:
    lines = [f"Scenario file '{file_path}' failed schema validation:"]
    for err in exc.errors():
        location = ".".join(str(part) for part in err["loc"]) or "<root>"
        lines.append(f"  - {location}: {err['msg']}")
    return "\n".join(lines)


def _validate_scenario_names(file_path: Path, scenarios: ScenarioFile) -> None:
    invalid = [
        name
        for name in scenarios.scenarios
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name)
    ]
    if invalid:
        raise ScenarioLoadError(
            f"Scenario file '{file_path}' has invalid scenario names: {sorted(invalid)}. "
            "Use only letters, numbers, underscores, and hyphens.",
            code="INVALID_SCENARIO_NAME",
        )


def coerce_inputs(graph, raw: dict[str, Any]) -> dict[str, Any]:
    coerced: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in graph.state_schema:
            coerced[key] = value
            continue
        coerced[key] = _coerce_value(graph.state_schema[key].type, value)
    return coerced


def _coerce_value(field_type: str, value: Any) -> Any:
    if not isinstance(value, str):
        return value
    lowered = value.lower()
    if lowered == "null":
        return None
    if field_type in {"boolean", "boolean | null"}:
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    return value
