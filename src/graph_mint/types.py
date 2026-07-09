from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field


PrimitiveType = Literal[
    "string",
    "boolean",
    "integer",
    "number",
    "object",
    "array",
    "null",
    "string | null",
    "boolean | null",
    "integer | null",
    "number | null",
    "object | null",
    "array | null",
]

# Canonical, framework-agnostic node kinds for the normalized IR.
# PASS A keeps framework-native `NodeSpec.kind: str` for compatibility and
# introduces `normalized_kind` as an optional scaffold field.
NodeKind = Literal["entry", "exit", "step", "router", "human_gate", "subgraph"]

# Canonical edge semantics. Kept optional in PASS A for backward compatibility.
EdgeKind = Literal["unconditional", "conditional", "fallback", "loop", "call", "return"]

# Optional semantic role that is orthogonal to structural node kind.
NodeRole = Literal["gate", "transform", "decision", "effect", "terminalizer"]

SourceFramework = Literal[
    "custom",
    "langgraph",
    "google_adk",
    "crewai",
    "autogen",
    "unknown",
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


class GraphMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_framework: SourceFramework | str | None = None
    source_version: str | None = None
    importer: str | None = None
    import_confidence: float | None = None
    original_entrypoints: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class NodeMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_framework: SourceFramework | str | None = None
    source_type: str | None = None
    source_id: str | None = None
    import_confidence: float | None = None
    tool_name: str | None = None
    notes: list[str] = Field(default_factory=list)


class EdgeMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    source_framework: SourceFramework | str | None = None
    source_type: str | None = None
    source_id: str | None = None
    import_confidence: float | None = None
    notes: list[str] = Field(default_factory=list)


class NodeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str

    # Framework-native node kind from authored/imported source. Left as str in
    # PASS A to avoid breaking existing fixtures and framework-specific inputs.
    kind: str

    # Optional canonical node kind for normalized IR workflows.
    normalized_kind: NodeKind | None = None

    # Optional semantic role independent from structural kind.
    role: NodeRole | None = None

    description: str | None = None
    reads: list[str] = Field(default_factory=list)
    writes: list[str] = Field(default_factory=list)

    tags: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)

    behavior: NodeBehavior

    metadata: NodeMetadata = Field(default_factory=NodeMetadata)
    annotations: dict[str, Any] = Field(default_factory=dict)
    overrides: dict[str, Any] = Field(default_factory=dict)


class EdgeSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    source: str
    target: str

    # Optional canonical edge kind. Adapters can set this when known.
    kind: EdgeKind | None = None

    condition: str
    priority: int = 1
    description: str | None = None

    metadata: EdgeMetadata = Field(default_factory=EdgeMetadata)
    annotations: dict[str, Any] = Field(default_factory=dict)
    overrides: dict[str, Any] = Field(default_factory=dict)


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

    metadata: GraphMetadata = Field(default_factory=GraphMetadata)
    annotations: dict[str, Any] = Field(default_factory=dict)
    overrides: dict[str, Any] = Field(default_factory=dict)

    @property
    def entry_node(self) -> str:
        """Canonical alias for entry_point (normalization scaffold)."""
        return self.entry_point

    @property
    def exit_nodes(self) -> list[str]:
        """Canonical alias for terminal_nodes (normalization scaffold)."""
        return self.terminal_nodes
