# Workflow Contract Testing Proposal

## Product Direction

`graph-mint` should evolve from a graph validation and mock simulation tool into a workflow contract tester for agent systems.

The distinction matters:

- Graph validation answers: "Is this graph structurally well-formed?"
- Simulation answers: "Given these mocked inputs and outputs, what path runs?"
- Scenario testing answers: "Did this named example behave as expected?"
- Contract testing answers: "Does every relevant path preserve the workflow guarantees?"
- Policy and invariant enforcement answers: "Which paths, nodes, or state transitions are semantically unsafe even if the graph runs?"

The current implementation already has a strong foundation:

- `GraphSpec` describes topology, state schema, nodes, edges, and execution policy.
- `GraphValidator` catches structural and static graph issues.
- `GraphSimulator` produces `SimulationResult` and `TraceStep` records.
- Scenario suites assert expected traces and final state.

The next layer should not replace those pieces. It should sit above them and analyze traces, node declarations, and workflow-level guarantees.

## Conceptual Model

### Graph Structure Validation

Structure validation is compile-time graph hygiene.

It should continue to check:

- Unknown entry points, edge sources, and edge targets.
- Duplicate node and edge IDs.
- Undeclared reads and writes.
- Unreachable nodes.
- Terminal reachability.
- Cycles and ambiguous routing priorities.

This layer does not know that a bug needs reproduction context. It only knows whether the graph is internally coherent.

### Simulation

Simulation is deterministic dry-run execution.

It should continue to:

- Initialize state from `state_schema` defaults and scenario inputs.
- Execute mocked node outputs.
- Evaluate edge conditions.
- Produce a trace.
- Stop at terminal nodes, no-edge-match, or max-steps.

Simulation proves that one concrete execution can run. It does not prove that all semantically important executions are safe.

### Scenario Testing

Scenario testing is example-based behavior checking.

It should continue to:

- Run named cases such as `bug_complete`, `bug_missing_repro`, and `unclear_needs_clarification`.
- Assert expected final state, ending node, and trace shape.
- Support expected failures for regression examples.
- Produce coverage summaries.

Scenarios are executable examples. They are necessary, but incomplete. They only cover cases the developer remembered to write.

### Contract Testing

Contract testing evaluates declared workflow guarantees against traces, graph topology, node contracts, and state flow.

It should answer:

- Can a terminal success path end without `final_status`?
- Can `finalize_triaged_bug` be reached without reproduction context?
- Does a node read state that is not guaranteed on every incoming path?
- Does every bug path either ask for missing information or finalize safely?
- Are effect nodes gated behind classification?

Contract testing turns implicit workflow assumptions into explicit, checkable rules.

### Policy And Invariant Enforcement

Policies are workflow-level trace rules. Invariants are state predicates that must hold before or after specific nodes, paths, or terminal states.

Examples:

- Any path reaching `finalize_triaged_bug` must have visited `check_bug_fields`.
- Any successful `END` path must have non-null `final_status`.
- Any node with `kind: tool` that writes `applied_label` must occur after `classify_ticket`.
- Any unknown issue must end with `final_status == "needs_clarification"`.

These checks are stricter than graph validation and broader than scenario assertions.

## Core Abstractions

### `NodeContract`

Purpose: make each node's state and semantic obligations explicit.

Suggested model:

```python
from typing import Any, Literal
from pydantic import BaseModel, Field

NodeRole = Literal["gate", "transform", "decision", "effect", "terminalizing"]

class StateAssertion(BaseModel):
    key: str
    op: Literal["exists", "not_null", "equals", "not_equals", "in", "is_true", "is_false"]
    value: Any = None

class NodeContract(BaseModel):
    node_id: str
    role: NodeRole
    requires: list[StateAssertion] = Field(default_factory=list)
    may_read: list[str] = Field(default_factory=list)
    must_write: dict[str, Any] = Field(default_factory=dict)
    must_not_overwrite: list[str] = Field(default_factory=list)
    preconditions: list[StateAssertion] = Field(default_factory=list)
    postconditions: list[StateAssertion] = Field(default_factory=list)
```

Relationship to current code:

- `NodeSpec.reads` and `NodeSpec.writes` remain the structural declaration.
- `NodeContract` says what those reads and writes must mean.
- `GraphValidator` can check that `NodeContract.node_id` exists and refers only to declared state keys.
- `ContractEvaluator` can check that actual `TraceStep.updates` satisfy the contract.

Example:

```yaml
nodes:
  apply_bug_label:
    role: effect
    requires:
      - key: ticket_type
        op: equals
        value: bug
    must_write:
      applied_label: bug
    must_not_overwrite:
      - final_status
```

### `WorkflowContract`

Purpose: define guarantees for the whole agent workflow.

Suggested model:

```python
class WorkflowContract(BaseModel):
    id: str
    graph_id: str
    description: str | None = None
    invariants: list["Invariant"] = Field(default_factory=list)
    path_policies: list["PathPolicy"] = Field(default_factory=list)
    gate_requirements: list["GateRequirement"] = Field(default_factory=list)
    node_contracts: dict[str, NodeContract] = Field(default_factory=dict)
```

Relationship to current code:

- `GraphSpec` remains the execution model.
- `WorkflowContract` is the semantic model.
- Contracts can be loaded from a separate YAML file first, then optionally embedded later.

### `PathPolicy`

Purpose: express trace-level rules.

Suggested model:

```python
class PathSelector(BaseModel):
    reaches: str | None = None
    ends_at: str | None = None
    state: list[StateAssertion] = Field(default_factory=list)
    visited: list[str] = Field(default_factory=list)

class PathPolicy(BaseModel):
    id: str
    description: str
    when: PathSelector
    must_visit: list[str] = Field(default_factory=list)
    must_not_visit_before: dict[str, str] = Field(default_factory=dict)
    final_state: list[StateAssertion] = Field(default_factory=list)
```

Example:

```yaml
path_policies:
  - id: bug_finalize_requires_bug_field_gate
    description: Complete bug finalization must pass through the bug completeness gate.
    when:
      reaches: finalize_triaged_bug
    must_visit:
      - check_bug_fields
    final_state:
      - key: has_repro
        op: is_true
      - key: has_expected_vs_actual
        op: is_true
```

### `GateRequirement`

Purpose: treat missing completeness checks as architecture issues.

Suggested model:

```python
class GateRequirement(BaseModel):
    id: str
    description: str
    applies_when: list[StateAssertion]
    gate_node: str
    required_before: list[str] = Field(default_factory=list)
    proves: list[StateAssertion] = Field(default_factory=list)
```

Example:

```yaml
gate_requirements:
  - id: bug_requires_repro_gate
    description: Bug paths need a gate proving reproduction context before finalization.
    applies_when:
      - key: ticket_type
        op: equals
        value: bug
    gate_node: check_bug_fields
    required_before:
      - finalize_triaged_bug
    proves:
      - key: has_repro
        op: not_null
      - key: has_expected_vs_actual
        op: not_null
```

This is intentionally different from a path policy. A path policy checks traces. A gate requirement states a design expectation: there must be a gate that proves a requirement before protected nodes are reachable.

### `Invariant`

Purpose: reusable state rules.

Suggested model:

```python
InvariantScope = Literal["workflow", "node_pre", "node_post", "terminal", "trace"]

class Invariant(BaseModel):
    id: str
    description: str
    scope: InvariantScope
    applies_to: list[str] = Field(default_factory=list)
    when: list[StateAssertion] = Field(default_factory=list)
    assert_: list[StateAssertion] = Field(default_factory=list)
```

YAML should use `assert` instead of `assert_`; the model can alias it.

Example:

```yaml
invariants:
  - id: successful_paths_have_final_status
    scope: terminal
    description: Successful terminal paths must produce a final status.
    when:
      - key: ended_at
        op: equals
        value: END
    assert:
      - key: final_status
        op: not_null
```

### `ContractViolation`

Purpose: produce actionable audit findings.

Suggested model:

```python
ViolationLevel = Literal["error", "warning", "info"]

class ContractViolation(BaseModel):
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
```

Keep this separate from `ValidationIssue`. Validation issues mean the graph is malformed. Contract violations mean the workflow may be semantically unsafe.

### `TraceAnalyzer`

Purpose: derive facts from `SimulationResult`.

Responsibilities:

- Convert `TraceStep` objects into visited node IDs.
- Determine first visit index for each node.
- Determine whether one node happened before another.
- Collect written state keys per node.
- Compare pre-state and post-state once the simulator records both.
- Identify terminal state.

V1 can operate on current `TraceStep.updates` and `SimulationResult.final_state`. A later phase should extend `TraceStep` with `state_before`, `state_after`, and `output_label`.

### `ContractEvaluator`

Purpose: evaluate `WorkflowContract` against graph specs and scenario results.

Responsibilities:

- Static checks against `GraphSpec`.
- Dynamic checks against `SimulationResult` traces.
- Aggregate violations across a scenario suite.
- Emit suggestions for missing gates, missing state keys, and unsafe terminal paths.

Suggested V1 signature:

```python
class ContractEvaluator:
    def evaluate_graph(self, graph: GraphSpec, contract: WorkflowContract) -> list[ContractViolation]:
        ...

    def evaluate_result(
        self,
        graph: GraphSpec,
        contract: WorkflowContract,
        result: SimulationResult,
        *,
        scenario_id: str | None = None,
    ) -> list[ContractViolation]:
        ...
```

## Spec Design

Use both forms eventually, but start with separate `contracts.yaml`.

### Recommendation

V1:

- Keep `graph.yaml` focused on topology, declared state, node reads and writes, mock behavior, and edges.
- Add sibling `contracts.yaml` for workflow contracts.
- Add `graph-mint audit examples/github_issue_triage/graph.yaml --contracts examples/github_issue_triage/contracts.yaml --all`.

Reason:

- It avoids breaking the existing strict `GraphSpec` schema.
- It keeps semantic policy iteration fast.
- It lets teams share one graph with multiple contract profiles later.

V2:

- Allow minimal inline node contract hints under `NodeSpec.contract`.
- Continue supporting external contract files for workflow-wide policy.

Inline contracts are convenient for local node obligations. Separate contracts are better for cross-node rules.

### GitHub Triage `contracts.yaml`

```yaml
version: "0.1"
contract_id: "github_issue_triage_contract"
graph_id: "github_issue_triage"

invariants:
  - id: successful_paths_have_final_status
    scope: terminal
    description: Successful terminal paths must produce a final status.
    when:
      - key: ended_at
        op: equals
        value: END
    assert:
      - key: final_status
        op: not_null

  - id: unknown_ends_needs_clarification
    scope: terminal
    description: Unknown issues must end as needs_clarification.
    when:
      - key: ticket_type
        op: equals
        value: unknown
    assert:
      - key: final_status
        op: equals
        value: needs_clarification

  - id: bug_end_has_bug_label
    scope: terminal
    description: Bug paths must apply the bug label before ending.
    when:
      - key: ticket_type
        op: equals
        value: bug
    assert:
      - key: applied_label
        op: equals
        value: bug

node_contracts:
  check_bug_fields:
    role: gate
    requires:
      - key: ticket_type
        op: equals
        value: bug
    may_read:
      - has_repro
      - has_expected_vs_actual

  apply_bug_label:
    role: effect
    requires:
      - key: ticket_type
        op: equals
        value: bug
    must_write:
      applied_label: bug
    must_not_overwrite:
      - final_status

  ask_for_missing_bug_info:
    role: terminalizing
    requires:
      - key: ticket_type
        op: equals
        value: bug
    must_write:
      final_status: waiting_for_user
    postconditions:
      - key: draft_comment
        op: not_null

  finalize_triaged_bug:
    role: terminalizing
    requires:
      - key: ticket_type
        op: equals
        value: bug
      - key: has_repro
        op: is_true
      - key: has_expected_vs_actual
        op: is_true
      - key: applied_label
        op: equals
        value: bug
    must_write:
      final_status: triaged_bug

path_policies:
  - id: no_path_bypasses_classification
    description: Every non-intake path must pass through classification.
    when:
      ends_at: END
    must_visit:
      - classify_ticket

  - id: bug_terminal_path_shape
    description: Bug terminal paths must either ask for missing info or finalize.
    when:
      ends_at: END
      state:
        - key: ticket_type
          op: equals
          value: bug
    must_visit_one_of:
      - ask_for_missing_bug_info
      - finalize_triaged_bug

  - id: bug_finalize_requires_gate
    description: Final bug triage must be preceded by bug field checking.
    when:
      reaches: finalize_triaged_bug
    must_visit:
      - check_bug_fields

  - id: unknown_branch_asks_clarification
    description: Unknown classification must ask a clarifying question.
    when:
      ends_at: END
      state:
        - key: ticket_type
          op: equals
          value: unknown
    must_visit:
      - ask_clarifying_question

  - id: labels_after_classification
    description: Label effects must not happen before classification.
    when:
      ends_at: END
    ordered:
      before: classify_ticket
      after_any:
        - apply_bug_label
        - apply_feature_label
        - apply_question_label
        - apply_needs_triage_label

gate_requirements:
  - id: bug_requires_repro_gate
    description: Bug finalization requires reproduction completeness to be checked.
    applies_when:
      - key: ticket_type
        op: equals
        value: bug
    gate_node: check_bug_fields
    required_before:
      - finalize_triaged_bug
    proves:
      - key: has_repro
        op: not_null
      - key: has_expected_vs_actual
        op: not_null

  - id: feature_requires_scope_gate
    description: Feature requests need explicit use-case clarity before a successful terminal state.
    applies_when:
      - key: ticket_type
        op: equals
        value: feature_request
    gate_node: check_feature_scope
    required_before:
      - END
    proves:
      - key: has_use_case
        op: not_null

  - id: label_effect_requires_classification
    description: Label application is an effect and requires prior classification.
    applies_when: []
    gate_node: classify_ticket
    required_before:
      - apply_bug_label
      - apply_feature_label
      - apply_question_label
      - apply_needs_triage_label
    proves:
      - key: ticket_type
        op: not_null
```

Note: V1 can support only a small subset of this syntax. For example, start with `requires`, `must_write`, `must_visit`, `must_visit_one_of`, `ordered`, and terminal `assert` checks.

## Execution Design

Build the pipeline as a layered runner:

1. Load graph with `load_graph`.
2. Validate graph with `GraphValidator`.
3. Load scenarios with `load_scenarios`.
4. Load contracts with `load_contracts`.
5. Validate contract references against the graph.
6. Run scenarios with `GraphSimulator`.
7. Assert scenario expectations.
8. Analyze each trace with `TraceAnalyzer`.
9. Evaluate contracts with `ContractEvaluator`.
10. Print a combined audit report.

The existing CLI flow should be preserved:

- `validate` remains structural.
- `simulate` remains one concrete run.
- `run` remains scenario testing.
- Add `audit` for contract testing.

Suggested command:

```bash
graph-mint audit examples/github_issue_triage/graph.yaml --all
```

Default contract discovery should mirror scenario discovery:

- If graph path is `graph.yaml`, use sibling `contracts.yaml`.
- Otherwise use `{graph_stem}_contracts.yaml`.

Suggested internal modules:

- `contracts.py`: Pydantic models and YAML loading.
- `contract_evaluator.py`: static and dynamic contract checks.
- `trace_analyzer.py`: derived trace facts.
- `runner.py`: extracted validate/simulate/assert/audit orchestration currently embedded in `cli.py`.
- `reports.py`: terminal formatting for validation, scenario, and contract results.

## Failure Discovery Model

The product value is not only "you violated rule X." It is "this workflow has an unstated requirement that is not guaranteed."

### Missing Gate Discovery

If a path reaches `finalize_triaged_bug` while `has_repro` or `has_expected_vs_actual` is `null`, the evaluator should not only say the invariant failed.

It should suggest:

- Add or strengthen a gate before `finalize_triaged_bug`.
- Declare that `check_bug_fields` proves `has_repro` and `has_expected_vs_actual`.
- Add edge conditions from the gate that separate complete and incomplete bug reports.

This turns a failed scenario into an architecture finding.

### Unguaranteed Read Discovery

The current validator uses a union-of-ancestors heuristic for read-before-write. That avoids false positives, but contract testing needs a stricter mode.

If a node reads `has_use_case`, and some incoming paths do not guarantee that key was provided or written, contract audit should report:

```text
UNGUARANTEED_READ: apply_feature_label can route based on has_use_case, but has_use_case is not guaranteed on every feature path.
Suggestion: mark has_use_case required for feature_request scenarios, add check_feature_scope, or provide a default contract.
```

This is not a malformed graph. It is an incomplete workflow contract.

### Unsafe Terminal Discovery

The current `feature_complete` scenario ends successfully with `final_status: null`.

Graph validation passes. Simulation passes. The scenario currently expects that null value.

A workflow invariant should flag it:

```text
CONTRACT VIOLATION: successful_paths_have_final_status
Scenario feature_complete ended at END with final_status=null.
Suggestion: add finalize_triaged_feature or make apply_feature_label terminalizing and write final_status.
```

That is the exact difference between scenario passing and workflow auditing.

### Inconsistent Writer Discovery

If multiple label nodes write `applied_label`, contracts can check that each branch writes the expected value:

- Bug writes `bug`.
- Feature writes `enhancement`.
- Question writes `question`.
- Unknown writes `needs-triage`.

If a branch writes a label inconsistently or not at all, the evaluator can attribute the failure to the node contract rather than only to a final-state mismatch.

### Unprovable Guarantee Discovery

Some requirements cannot be proven from current graph metadata.

Example:

```text
UNPROVABLE_GATE: feature_requires_scope_gate references check_feature_scope, but no such node exists.
Suggestion: add a feature scope gate or relax the contract to allow direct finalization when has_use_case is true.
```

This is useful because it separates "the workflow is wrong" from "the workflow may be right, but the contract is not modeled."

## GitHub Triage Contract Examples

### Workflow-Level Contracts

1. No successful path should terminate at `END` without non-null `final_status`.
2. Any issue with `ticket_type == "unknown"` must end with `final_status == "needs_clarification"`.
3. Any issue with `ticket_type == "bug"` must end with `applied_label == "bug"`.
4. Any path that writes a `draft_comment` to request clarification must end in a waiting or clarification status.
5. Any issue with `ticket_type == "feature_request"` must either prove `has_use_case == true` or ask for scope before ending.

### Node-Level Contracts

1. `check_bug_fields` is a gate and requires `ticket_type == "bug"`.
2. `apply_bug_label` is an effect node and must write `applied_label == "bug"`.
3. `ask_for_missing_bug_info` is terminalizing and must write `final_status == "waiting_for_user"`.
4. `ask_clarifying_question` is terminalizing and must write `final_status == "needs_clarification"` and a non-null `draft_comment`.
5. `finalize_triaged_bug` is terminalizing and requires `has_repro == true`, `has_expected_vs_actual == true`, and `applied_label == "bug"`.

### Path Policies

1. Any path ending at `END` must have visited `classify_ticket`.
2. Any path reaching `finalize_triaged_bug` must have visited `check_bug_fields`.
3. Any bug path ending at `END` must have visited either `ask_for_missing_bug_info` or `finalize_triaged_bug`.
4. Any unknown path ending at `END` must have visited `ask_clarifying_question`.
5. No label application node may occur before `classify_ticket`.

### Gate Requirements

1. Bug paths require `check_bug_fields` before `finalize_triaged_bug`.
2. Feature request paths require a feature scope gate before successful terminal completion.
3. Label application requires prior classification.

### Violations The Current Example Should Detect

The current GitHub triage graph should likely produce these findings once contracts are enabled:

- `feature_complete` reaches `END` with `final_status: null`.
- There is no explicit `check_feature_scope` gate node, even though feature behavior depends on `has_use_case`.
- `ask_for_feature_scope` writes `final_status: triaged_feature` while asking for more scope; a stricter policy may expect `waiting_for_user`.
- `check_bug_fields` reads bug completeness fields but does not write a normalized proof such as `bug_fields_complete`.
- `finalize_triaged_bug` reads only `applied_label`; its contract requires repro state, but the node does not declare those reads today.

## V1 Implementation Roadmap

### Phase 1: Contract Schema And Loading

Keep:

- `GraphSpec`, `NodeSpec`, `StateField`, `EdgeSpec`.
- Existing strict graph YAML.
- Existing scenarios.

Add:

- `src/graph_mint/contracts.py`.
- Pydantic models for `WorkflowContract`, `NodeContract`, `PathPolicy`, `GateRequirement`, `Invariant`, and `ContractViolation`.
- `load_contracts(path)`.
- Contract reference validation: unknown node IDs, unknown state keys, unknown terminal IDs.

Tests:

- Valid contract file loads.
- Unknown node in contract fails.
- Unknown state key in contract fails.
- Default contract path discovery works.

Do not build:

- Full expression language.
- Path enumeration.
- LLM-based inference.

### Phase 2: Trace Analysis And Scenario Audit

Add:

- `src/graph_mint/trace_analyzer.py`.
- `TraceFacts` with visited nodes, node order, final state, written keys, and terminal.
- `src/graph_mint/contract_evaluator.py`.
- Evaluation for terminal invariants, node `must_write`, `requires`, `must_visit`, `must_visit_one_of`, and simple ordering policies.

Tests:

- `feature_complete` violates `successful_paths_have_final_status`.
- Bug complete path satisfies bug policies.
- Unknown path satisfies clarification policy.
- A broken label value is attributed to the correct node contract.

Do not build:

- Static all-path proof.
- Symbolic execution.
- Property-based generation.

### Phase 3: CLI Audit Command

Add:

- `graph-mint audit`.
- Contract discovery next to graph files.
- Rich output sections for structural validation, scenario results, contract violations, and expected failures.
- Exit code policy:
  - `0` when graph validates, scenarios pass, and no contract errors exist.
  - `1` for validation errors, scenario failures, or contract errors.
  - Warnings do not fail unless `--strict`.

Refactor:

- Move scenario orchestration out of `cli.py` into `runner.py` before adding more logic.

Tests:

- CLI audit succeeds on safe subset.
- CLI audit fails on `feature_complete` final status violation.
- `--strict` upgrades warnings.

Do not build:

- JSON/JUnit reports yet unless needed for CI.

### Phase 4: Better State Guarantees

Add:

- Stricter guaranteed-read analysis.
- Incoming path guarantee checks.
- Optional normalized proof fields such as `bug_fields_complete` and `feature_scope_complete`.

Refactor:

- Extend `TraceStep` to include `state_before`, `state_after`, and selected mock output label.

Tests:

- Node reads a state key that is only present on some incoming paths.
- Gate proves a state assertion before protected node.
- Missing gate produces `UNPROVABLE_GATE`.

Do not build:

- Complete formal verification.

### Phase 5: Reports And CI Surface

Add:

- `--format text|json`.
- Machine-readable `ContractViolation` output.
- Coverage grouped by scenarios and contracts.
- Documentation for writing contract files.

Tests:

- JSON report schema.
- Contract report includes code, level, contract ID, scenario ID, trace, and suggestion.

Do not build:

- UI.
- Runtime adapters.
- Live GitHub/LLM execution.

## CLI And UX Direction

The CLI should feel like an auditor with layered findings.

Suggested output shape:

```text
graph-mint audit examples/github_issue_triage/graph.yaml --all

STRUCTURE
  OK  graph is structurally valid
  WARN REQUIRED_AT_START issue_text must be provided at runtime

SCENARIOS
  PASS bug_missing_repro
  PASS bug_complete
  PASS feature_needs_scope
  PASS feature_complete
  PASS question_how_to
  PASS unclear_needs_clarification
  XFAIL ambiguous_edges reproduced validation failure PRIORITY_AMBIGUITY
  XFAIL no_edge_match_bug_fields reproduced simulation failure

CONTRACTS
  FAIL successful_paths_have_final_status
       scenario: feature_complete
       trace: ticket_intake -> classify_ticket -> apply_feature_label -> END
       final_status was null
       suggestion: add finalize_triaged_feature or make apply_feature_label write final_status

  WARN feature_requires_scope_gate
       no node named check_feature_scope exists
       suggestion: add an explicit feature scope gate before feature terminal paths

SUMMARY
  structure: valid
  scenarios: 6 passed, 6 expected failures reproduced
  contracts: 1 error, 1 warning
  result: unsafe workflow contract
```

Use distinct labels:

- `OK`: structural or audit section passed.
- `PASS`: scenario passed.
- `XFAIL`: expected failure reproduced.
- `FAIL`: unexpected scenario failure or contract error.
- `WARN`: contract risk that does not fail by default.
- `UNSAFE`: at least one contract error exists.

Avoid saying "simulation passed" as the final answer when contracts fail. Say "simulation passed, contract unsafe."

## What Not To Build Yet

Do not build UI, live GitHub calls, real LLM execution, sandbox orchestration, importers/exporters, or symbolic all-path verification in the first pass.

The most valuable V1 is a code-first contract auditor that can run locally and in CI against mocked traces.

## Opinionated Starting Point

The first real contract should be:

```yaml
id: successful_paths_have_final_status
scope: terminal
assert:
  - key: final_status
    op: not_null
```

It will immediately demonstrate why contract testing is different from the current scenario runner, because `feature_complete` currently passes while still ending with `final_status: null`.
