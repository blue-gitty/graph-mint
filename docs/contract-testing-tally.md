# Contract Testing Tally

This file tracks the phased migration from graph validation and simulation toward workflow contract testing.

Status legend:

- `[ ]` not started
- `[~]` in progress
- `[x]` complete
- `[!]` blocked or needs decision

## Phase 0: Direction And Design

Status: `[x]`

Goal: define the contract-testing architecture without changing runtime behavior.

Completed:

- `[x]` Clarify product shift from graph validator to workflow contract tester.
- `[x]` Identify current extension points: `GraphSpec`, `GraphValidator`, `GraphSimulator`, scenarios, traces, and CLI.
- `[x]` Draft contract-testing proposal in `docs/workflow-contract-testing-proposal.md`.

Do not build in this phase:

- Runtime contract evaluator.
- CLI command changes.
- YAML schema changes.

## Phase 1: Contract Schema And Loading

Status: `[ ]`

Goal: add contract models and YAML loading while preserving the existing graph spec.

Tasks:

- `[ ]` Add `src/graph_mint/contracts.py`.
- `[ ]` Add `WorkflowContract`, `NodeContract`, `PathPolicy`, `GateRequirement`, `Invariant`, and `ContractViolation`.
- `[ ]` Add `load_contracts(path)`.
- `[ ]` Add default contract path discovery for sibling `contracts.yaml`.
- `[ ]` Validate contract references against `GraphSpec`.
- `[ ]` Add `examples/github_issue_triage/contracts.yaml`.

Tests:

- `[ ]` Valid contract file loads.
- `[ ]` Unknown node reference fails.
- `[ ]` Unknown state key reference fails.
- `[ ]` Invalid contract YAML reports a friendly error.

Do not build in this phase:

- Full contract evaluation.
- CLI audit command.
- Path enumeration.

## Phase 2: Trace Analyzer And Contract Evaluator

Status: `[ ]`

Goal: evaluate simple contracts against scenario simulation results.

Tasks:

- `[ ]` Add `src/graph_mint/trace_analyzer.py`.
- `[ ]` Add trace facts: visited nodes, first visit index, final state, terminal node, and updated keys.
- `[ ]` Add `src/graph_mint/contract_evaluator.py`.
- `[ ]` Evaluate terminal invariants.
- `[ ]` Evaluate node `requires`.
- `[ ]` Evaluate node `must_write`.
- `[ ]` Evaluate path `must_visit`.
- `[ ]` Evaluate path `must_visit_one_of`.
- `[ ]` Evaluate simple ordering policies.

Tests:

- `[ ]` `feature_complete` violates non-null `final_status`.
- `[ ]` `bug_complete` satisfies bug finalization policy.
- `[ ]` `unclear_needs_clarification` satisfies unknown clarification policy.
- `[ ]` A wrong label update is reported as a node contract violation.

Do not build in this phase:

- Static all-path proof.
- Symbolic execution.
- JSON/JUnit output.

## Phase 3: CLI Audit Command

Status: `[ ]`

Goal: expose contract testing as a first-class local workflow.

Tasks:

- `[ ]` Extract scenario orchestration from `cli.py` into `runner.py`.
- `[ ]` Add `graph-mint audit`.
- `[ ]` Auto-discover `contracts.yaml`.
- `[ ]` Print separate sections for structure, scenarios, expected failures, contracts, and summary.
- `[ ]` Add `--strict` to fail on warnings.
- `[ ]` Define exit codes for validation errors, scenario failures, and contract errors.

Tests:

- `[ ]` Audit command runs GitHub triage scenarios.
- `[ ]` Audit exits non-zero on contract error.
- `[ ]` Expected failure scenarios remain distinguishable from unsafe paths.
- `[ ]` `--strict` turns warnings into failing audit results.

Do not build in this phase:

- UI.
- Live LLM/tool execution.
- CI report formats unless needed immediately.

## Phase 4: State Guarantees And Gate Discovery

Status: `[ ]`

Goal: detect missing gates and state keys that are necessary but not guaranteed.

Tasks:

- `[ ]` Add stricter guaranteed-read analysis separate from existing validator warnings.
- `[ ]` Detect nodes that read fields not guaranteed on every relevant incoming path.
- `[ ]` Detect gate requirements that reference missing gate nodes.
- `[ ]` Detect protected nodes reachable without declared gates.
- `[ ]` Extend `TraceStep` with `state_before`, `state_after`, and selected mock output label.

Tests:

- `[ ]` Missing feature scope gate is reported.
- `[ ]` Missing bug completeness proof is reported.
- `[ ]` Node contract preconditions are checked against trace state before execution.
- `[ ]` Node contract postconditions are checked against trace state after execution.

Do not build in this phase:

- Complete formal verification.
- Automatic graph rewriting.
- LLM-generated suggestions.

## Phase 5: Reports And CI Surface

Status: `[ ]`

Goal: make contract audit results useful in CI and review workflows.

Tasks:

- `[ ]` Add `--format text|json`.
- `[ ]` Emit machine-readable contract violations.
- `[ ]` Include scenario ID, contract ID, trace, node ID, state key, and suggestion in JSON output.
- `[ ]` Add contract coverage summary.
- `[ ]` Document contract authoring patterns.

Tests:

- `[ ]` JSON report output is stable.
- `[ ]` Contract violation schema is covered.
- `[ ]` CLI text output remains readable.

Do not build in this phase:

- Browser UI.
- Runtime framework importers.
- Real GitHub API calls.

## Current Anchor Finding

The first expected audit finding should be:

- `[ ]` `feature_complete` currently passes scenario testing while ending with `final_status: null`.

This should become the first proof point that contract testing catches semantic workflow gaps that graph validation and scenario tests can miss.
