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

Status: `[x]`

Goal: add contract models and YAML loading while preserving the existing graph spec.

Tasks:

- `[x]` Add `src/graph_mint/contracts.py`.
- `[x]` Add `WorkflowContract`, `NodeContract`, `PathPolicy`, `GateRequirement`, `Invariant`, and `ContractViolation`.
- `[x]` Add `load_contracts(path)`.
- `[x]` Add default contract path discovery for sibling `contracts.yaml`.
- `[x]` Validate contract references against `GraphSpec`.
- `[x]` Add `examples/github_issue_triage/contracts.yaml`.

Tests:

- `[x]` Valid contract file loads.
- `[x]` Unknown node reference fails.
- `[x]` Unknown state key reference fails.
- `[x]` Invalid contract YAML reports a friendly error.

Do not build in this phase:

- Full contract evaluation.
- CLI audit command.
- Path enumeration.

## Phase 2: Disprover Core

Status: `[ ]`

Goal: falsify workflow laws with witness traces, not echo mock outputs.

Principle: contracts are **laws**, not answer keys. See `docs/disprover-design.md`.

### Phase 2a: Trace Evaluator

Status: `[x]`

Tasks:

- `[x]` Add `src/graph_mint/trace_analyzer.py` with `TraceFacts`.
- `[x]` Add `src/graph_mint/contract_evaluator.py`.
- `[x]` Evaluate terminal invariants (`scope: terminal`).
- `[x]` Evaluate path `must_visit`, `must_visit_one_of`, and `ordered` policies.
- `[x]` Evaluate gate requirements (trace reached protected node without gate).
- `[x]` Return `ContractViolation` with witness trace on every failure.

Tests:

- `[x]` `feature_complete` inputs violate `successful_paths_have_final_status` with witness trace.
- `[x]` `bug_complete` inputs satisfy bug path policies.
- `[x]` `unclear_needs_clarification` inputs satisfy unknown clarification invariant.

Do not evaluate in 2a:

- `NodeContract.must_write` (tautological against mocks).
- CLI wiring.

### Phase 2b: Static Path Checker

Tasks:

- `[ ]` Add `src/graph_mint/static_path_checker.py`.
- `[ ]` Check `must_visit` policies on `when.reaches` via graph DFS.
- `[ ]` Check `ordered` policies via path enumeration to terminal.
- `[ ]` Emit `STATIC_PATH_VIOLATION` as warning with topological witness path.

Tests:

- `[ ]` Broken graph with bypass edge produces static path violation.
- `[ ]` Condition-guarded bypass produces warning, not error.

### Phase 2c: Counterexample Finder

Tasks:

- `[ ]` Add `src/graph_mint/counterexample_finder.py`.
- `[ ]` Add bounded input enumeration for route-driving state keys.
- `[ ]` Run simulator over input grid; collect violations via `ContractEvaluator`.
- `[ ]` Add minimal witness shrinker (drop optional keys, simplify booleans).
- `[ ]` Add `Counterexample` result type with inputs + trace + violation.

Tests:

- `[ ]` Finder discovers `successful_paths_have_final_status` without referencing scenario name.
- `[ ]` Finder returns no violations for bug/unknown happy paths in current graph.
- `[ ]` Shrinker produces minimal reproducing inputs.

Do not build in this phase:

- Hypothesis / property-based library dependency.
- Symbolic condition solving.
- JSON/JUnit output.

## Phase 3: CLI Audit Command

Status: `[ ]`

Goal: expose the disprover as a first-class local workflow.

Tasks:

- `[ ]` Extract scenario orchestration from `cli.py` into `runner.py`.
- `[ ]` Add `graph-mint audit`.
- `[ ]` Auto-discover `contracts.yaml`.
- `[ ]` Print sections: STRUCTURE, CONTRACT LINT, STATIC PATHS, DISPROVE, SCENARIOS, SUMMARY.
- `[ ]` Add `--strict` to fail on warnings.
- `[ ]` Define exit codes: validation errors, scenario failures, disprove errors.

Tests:

- `[ ]` Audit DISPROVE section flags `feature_complete` counterexample.
- `[ ]` Audit exits non-zero on disprove errors.
- `[ ]` Expected failure scenarios remain distinguishable from unsafe paths.
- `[ ]` `--strict` turns static path warnings into failing audit results.

Do not build in this phase:

- UI.
- Live LLM/tool execution.
- CI report formats unless needed immediately.

## Phase 4: Mutation Testing And Gate Discovery

Status: `[ ]`

Goal: prove the disprover catches breaks; surface missing gates and unguaranteed reads.

Tasks:

- `[ ]` Add mutation harness: remove edge, swap condition, skip gate, drop write.
- `[ ]` Assert each mutation triggers expected contract violation.
- `[ ]` Add stricter guaranteed-read analysis separate from existing validator warnings.
- `[ ]` Detect nodes that read fields not guaranteed on every relevant incoming path.
- `[ ]` Extend `TraceStep` with `state_before`, `state_after`, and selected mock output label.

Tests:

- `[ ]` Removing bug gate edge triggers path policy violation.
- `[ ]` Missing feature scope gate is reported by static or dynamic checker.
- `[ ]` Mutation the disprover misses is treated as a test failure.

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

The first expected disprove finding:

- `[x]` Input `{ticket_type: feature_request, has_use_case: true}` reaches `END` with `final_status: null`.
- `[x]` The scenario suite currently accepts this as `feature_complete` PASS.
- `[x]` The disprover flags it via `successful_paths_have_final_status` without naming that scenario.

This is the proof point that contract testing catches semantic workflow gaps scenarios can miss.
