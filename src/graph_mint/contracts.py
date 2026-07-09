from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .types import GraphSpec

# Trace and simulation metadata keys allowed in contract assertions.
META_STATE_KEYS = frozenset({"ended_at"})

NodeRole = Literal["gate", "transform", "decision", "effect", "terminalizing"]
AssertionOp = Literal[
    "exists", "not_null", "equals", "not_equals", "in", "is_true", "is_false"
]
InvariantScope = Literal["workflow", "node_pre", "node_post", "terminal", "trace"]
ViolationLevel = Literal["error", "warning", "info"]


class ContractLoadError(Exception):
    """Raised when a contract file cannot be read or fails schema validation."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


class StateAssertion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    op: AssertionOp
    value: Any = None


class NodeContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: NodeRole
    requires: list[StateAssertion] = Field(default_factory=list)
    may_read: list[str] = Field(default_factory=list)
    must_write: dict[str, Any] = Field(default_factory=dict)
    must_not_overwrite: list[str] = Field(default_factory=list)
    preconditions: list[StateAssertion] = Field(default_factory=list)
    postconditions: list[StateAssertion] = Field(default_factory=list)


class PathSelector(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reaches: str | None = None
    ends_at: str | None = None
    state: list[StateAssertion] = Field(default_factory=list)
    visited: list[str] = Field(default_factory=list)


class OrderPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    before: str
    after_any: list[str] = Field(default_factory=list)


class PathPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    when: PathSelector
    must_visit: list[str] = Field(default_factory=list)
    must_visit_one_of: list[str] = Field(default_factory=list)
    must_not_visit_before: dict[str, str] = Field(default_factory=dict)
    final_state: list[StateAssertion] = Field(default_factory=list)
    ordered: OrderPolicy | None = None


class GateRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    applies_when: list[StateAssertion] = Field(default_factory=list)
    gate_node: str
    required_before: list[str] = Field(default_factory=list)
    proves: list[StateAssertion] = Field(default_factory=list)


class Invariant(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    description: str
    scope: InvariantScope
    applies_to: list[str] = Field(default_factory=list)
    when: list[StateAssertion] = Field(default_factory=list)
    assertions: list[StateAssertion] = Field(default_factory=list, alias="assert")


class ContractViolation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    level: ViolationLevel
    message: str
    contract_id: str | None = None
    node_id: str | None = None
    edge_id: str | None = None
    scenario_id: str | None = None
    trace: list[str] = Field(default_factory=list)
    state_key: str | None = None
    suggestion: str | None = None
    inputs: dict[str, Any] | None = None


class WorkflowContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    contract_id: str
    graph_id: str
    description: str | None = None
    invariants: list[Invariant] = Field(default_factory=list)
    path_policies: list[PathPolicy] = Field(default_factory=list)
    gate_requirements: list[GateRequirement] = Field(default_factory=list)
    node_contracts: dict[str, NodeContract] = Field(default_factory=dict)


@dataclass
class ContractReferenceIssue:
    code: str
    level: Literal["error", "warning"]
    message: str
    contract_section: str | None = None
    node_id: str | None = None
    state_key: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ContractReferenceReport:
    issues: list[ContractReferenceIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        return [issue.message for issue in self.issues if issue.level == "error"]

    @property
    def warnings(self) -> list[str]:
        return [issue.message for issue in self.issues if issue.level == "warning"]

    @property
    def ok(self) -> bool:
        return not any(issue.level == "error" for issue in self.issues)

    def by_code(self, code: str) -> list[ContractReferenceIssue]:
        return [issue for issue in self.issues if issue.code == code]


def default_contracts_path(graph_path: str | Path) -> Path:
    path = Path(graph_path)
    if path.name == "graph.yaml":
        return path.with_name("contracts.yaml")
    return path.with_name(f"{path.stem}_contracts.yaml")


def load_contracts(path: str | Path) -> WorkflowContract:
    file_path = Path(path)

    if not file_path.exists():
        raise ContractLoadError(f"Contract file not found: {file_path}", code="FILE_NOT_FOUND")

    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ContractLoadError(
            f"Could not read contract file '{file_path}': {exc}",
            code="READ_ERROR",
        ) from exc

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ContractLoadError(
            f"Invalid YAML in contract file '{file_path}': {exc}",
            code="INVALID_YAML",
        ) from exc

    if data is None:
        raise ContractLoadError(f"Contract file '{file_path}' is empty", code="EMPTY_FILE")
    if not isinstance(data, dict):
        raise ContractLoadError(
            f"Contract file '{file_path}' must be a mapping at the top level, got {type(data).__name__}",
            code="INVALID_TOP_LEVEL",
        )

    try:
        return WorkflowContract.model_validate(data)
    except ValidationError as exc:
        raise ContractLoadError(
            _format_validation_error(file_path, exc),
            code="SCHEMA_VALIDATION",
        ) from exc


def validate_contract_references(
    graph: GraphSpec,
    contract: WorkflowContract,
) -> ContractReferenceReport:
    report = ContractReferenceReport()
    node_ids = {node.id for node in graph.nodes}
    terminal_ids = set(graph.terminal_nodes)
    valid_nodes = node_ids | terminal_ids
    state_keys = set(graph.state_schema.keys()) | META_STATE_KEYS

    if contract.graph_id != graph.graph_id:
        report.issues.append(
            ContractReferenceIssue(
                code="GRAPH_ID_MISMATCH",
                level="warning",
                message=(
                    f"contract graph_id '{contract.graph_id}' does not match "
                    f"graph spec graph_id '{graph.graph_id}'"
                ),
                contract_section="graph_id",
            )
        )

    seen_ids: dict[str, str] = {}
    for invariant in contract.invariants:
        _track_id(seen_ids, invariant.id, "invariants", report)
        _check_node_refs(
            report,
            valid_nodes,
            invariant.applies_to,
            section="invariants",
            contract_id=invariant.id,
            field="applies_to",
        )
        _check_state_assertions(report, state_keys, invariant.when, "invariants", invariant.id, "when")
        _check_state_assertions(
            report,
            state_keys,
            invariant.assertions,
            "invariants",
            invariant.id,
            "assert",
        )

    for policy in contract.path_policies:
        _track_id(seen_ids, policy.id, "path_policies", report)
        selector = policy.when
        if selector.reaches is not None:
            _check_node_ref(
                report,
                valid_nodes,
                selector.reaches,
                section="path_policies",
                contract_id=policy.id,
                field="when.reaches",
            )
        if selector.ends_at is not None:
            _check_node_ref(
                report,
                valid_nodes,
                selector.ends_at,
                section="path_policies",
                contract_id=policy.id,
                field="when.ends_at",
            )
        _check_node_refs(
            report,
            valid_nodes,
            selector.visited,
            section="path_policies",
            contract_id=policy.id,
            field="when.visited",
        )
        _check_state_assertions(
            report,
            state_keys,
            selector.state,
            "path_policies",
            policy.id,
            "when.state",
        )
        _check_node_refs(
            report,
            valid_nodes,
            policy.must_visit,
            section="path_policies",
            contract_id=policy.id,
            field="must_visit",
        )
        _check_node_refs(
            report,
            valid_nodes,
            policy.must_visit_one_of,
            section="path_policies",
            contract_id=policy.id,
            field="must_visit_one_of",
        )
        for node_id, before_node in policy.must_not_visit_before.items():
            _check_node_ref(
                report,
                valid_nodes,
                node_id,
                section="path_policies",
                contract_id=policy.id,
                field="must_not_visit_before",
            )
            _check_node_ref(
                report,
                valid_nodes,
                before_node,
                section="path_policies",
                contract_id=policy.id,
                field="must_not_visit_before",
            )
        _check_state_assertions(
            report,
            state_keys,
            policy.final_state,
            "path_policies",
            policy.id,
            "final_state",
        )
        if policy.ordered is not None:
            _check_node_ref(
                report,
                valid_nodes,
                policy.ordered.before,
                section="path_policies",
                contract_id=policy.id,
                field="ordered.before",
            )
            _check_node_refs(
                report,
                valid_nodes,
                policy.ordered.after_any,
                section="path_policies",
                contract_id=policy.id,
                field="ordered.after_any",
            )

    for gate in contract.gate_requirements:
        _track_id(seen_ids, gate.id, "gate_requirements", report)
        _check_node_ref(
            report,
            valid_nodes,
            gate.gate_node,
            section="gate_requirements",
            contract_id=gate.id,
            field="gate_node",
        )
        _check_node_refs(
            report,
            valid_nodes,
            gate.required_before,
            section="gate_requirements",
            contract_id=gate.id,
            field="required_before",
        )
        _check_state_assertions(
            report,
            state_keys,
            gate.applies_when,
            "gate_requirements",
            gate.id,
            "applies_when",
        )
        _check_state_assertions(
            report,
            state_keys,
            gate.proves,
            "gate_requirements",
            gate.id,
            "proves",
        )

    for node_id, node_contract in contract.node_contracts.items():
        _check_node_ref(
            report,
            valid_nodes,
            node_id,
            section="node_contracts",
            contract_id=node_id,
            field="node_id",
        )
        _check_state_assertions(
            report,
            state_keys,
            node_contract.requires,
            "node_contracts",
            node_id,
            "requires",
        )
        _check_state_assertions(
            report,
            state_keys,
            node_contract.preconditions,
            "node_contracts",
            node_id,
            "preconditions",
        )
        _check_state_assertions(
            report,
            state_keys,
            node_contract.postconditions,
            "node_contracts",
            node_id,
            "postconditions",
        )
        _check_state_keys(
            report,
            state_keys,
            node_contract.may_read,
            section="node_contracts",
            contract_id=node_id,
            field="may_read",
        )
        _check_state_keys(
            report,
            state_keys,
            node_contract.must_not_overwrite,
            section="node_contracts",
            contract_id=node_id,
            field="must_not_overwrite",
        )
        _check_state_keys(
            report,
            state_keys,
            list(node_contract.must_write.keys()),
            section="node_contracts",
            contract_id=node_id,
            field="must_write",
        )

    return report


def _track_id(
    seen_ids: dict[str, str],
    contract_id: str,
    section: str,
    report: ContractReferenceReport,
) -> None:
    if contract_id in seen_ids:
        report.issues.append(
            ContractReferenceIssue(
                code="DUPLICATE_CONTRACT_ID",
                level="error",
                message=(
                    f"duplicate contract id '{contract_id}' in {section} "
                    f"(already declared in {seen_ids[contract_id]})"
                ),
                contract_section=section,
                details={"contract_id": contract_id},
            )
        )
        return
    seen_ids[contract_id] = section


def _check_node_ref(
    report: ContractReferenceReport,
    valid_nodes: set[str],
    node_id: str,
    *,
    section: str,
    contract_id: str,
    field: str,
) -> None:
    if node_id in valid_nodes:
        return
    report.issues.append(
        ContractReferenceIssue(
            code="UNKNOWN_NODE_REF",
            level="error",
            message=(
                f"{section} '{contract_id}' references unknown node '{node_id}' in {field}"
            ),
            contract_section=section,
            node_id=node_id,
            details={"contract_id": contract_id, "field": field},
        )
    )


def _check_node_refs(
    report: ContractReferenceReport,
    valid_nodes: set[str],
    node_ids: list[str],
    *,
    section: str,
    contract_id: str,
    field: str,
) -> None:
    for node_id in node_ids:
        _check_node_ref(
            report,
            valid_nodes,
            node_id,
            section=section,
            contract_id=contract_id,
            field=field,
        )


def _check_state_keys(
    report: ContractReferenceReport,
    state_keys: set[str],
    keys: list[str],
    *,
    section: str,
    contract_id: str,
    field: str,
) -> None:
    for key in keys:
        if key in state_keys:
            continue
        report.issues.append(
            ContractReferenceIssue(
                code="UNKNOWN_STATE_KEY",
                level="error",
                message=(
                    f"{section} '{contract_id}' references unknown state key '{key}' in {field}"
                ),
                contract_section=section,
                state_key=key,
                details={"contract_id": contract_id, "field": field},
            )
        )


def _check_state_assertions(
    report: ContractReferenceReport,
    state_keys: set[str],
    assertions: list[StateAssertion],
    section: str,
    contract_id: str,
    field: str,
) -> None:
    _check_state_keys(
        report,
        state_keys,
        [assertion.key for assertion in assertions],
        section=section,
        contract_id=contract_id,
        field=field,
    )


def _format_validation_error(file_path: Path, exc: ValidationError) -> str:
    lines = [f"Contract file '{file_path}' failed schema validation:"]
    for err in exc.errors():
        location = ".".join(str(part) for part in err["loc"]) or "<root>"
        lines.append(f"  - {location}: {err['msg']}")
    return "\n".join(lines)