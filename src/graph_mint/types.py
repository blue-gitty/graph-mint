from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


PrimitiveType = Literal[
    "string", "boolean", "integer", "number", "object", "array", "null",
    "string | null", "boolean | null", "integer | null", "number | null", "object | null", "array | null"
]


class StateField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: PrimitiveType
    default: Any = None
    required_at_start: bool = False
    description: str | None = None


class MockOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    weight: float = 1.0
    state_updates: dict[str, Any] = Field(default_factory=dict)


class NodeBehavior(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["mock"] = "mock"
    mock_outputs: list[MockOutput] = Field(default_factory=list)


class NodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: str
    description: str | None = None
    reads: list[str] = Field(default_factory=list)
    writes: list[str] = Field(default_factory=list)
    behavior: NodeBehavior


class EdgeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    source: str
    target: str
    condition: str
    priority: int = 1


class ExecutionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_steps: int = 20
    default_edge_policy: Literal["first_match"] = "first_match"
    on_no_edge_match: Literal["error", "end"] = "error"
    allow_cycles: bool = False
    collect_trace: bool = True
    branch_mode: Literal["deterministic", "weighted_random"] = "deterministic"


class ExportSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    targets: list[str] = Field(default_factory=list)


class GraphSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    graph_id: str
    entry_point: str
    description: str | None = None
    state_schema: dict[str, StateField]
    nodes: list[NodeSpec]
    edges: list[EdgeSpec]
    terminal_nodes: list[str]
    execution: ExecutionSpec = Field(default_factory=ExecutionSpec)
    export: ExportSpec = Field(default_factory=ExportSpec)
