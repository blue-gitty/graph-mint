from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from .types import GraphSpec


class GraphLoadError(Exception):
    """Raised when a graph spec cannot be read or fails schema validation."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


def load_graph(path: str | Path) -> GraphSpec:
    file_path = Path(path)

    if not file_path.exists():
        raise GraphLoadError(f"Graph spec not found: {file_path}", code="FILE_NOT_FOUND")

    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise GraphLoadError(
            f"Could not read graph spec '{file_path}': {exc}",
            code="READ_ERROR",
        ) from exc

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise GraphLoadError(f"Invalid YAML in '{file_path}': {exc}", code="INVALID_YAML") from exc

    if data is None:
        raise GraphLoadError(f"Graph spec '{file_path}' is empty", code="EMPTY_FILE")
    if not isinstance(data, dict):
        raise GraphLoadError(
            f"Graph spec '{file_path}' must be a mapping at the top level, got {type(data).__name__}",
            code="INVALID_TOP_LEVEL",
        )

    try:
        return GraphSpec.model_validate(data)
    except ValidationError as exc:
        raise GraphLoadError(
            _format_validation_error(file_path, exc),
            code="SCHEMA_VALIDATION",
        ) from exc


def _format_validation_error(file_path: Path, exc: ValidationError) -> str:
    lines = [f"Graph spec '{file_path}' failed schema validation:"]
    for err in exc.errors():
        location = ".".join(str(part) for part in err["loc"]) or "<root>"
        lines.append(f"  - {location}: {err['msg']}")
    return "\n".join(lines)
