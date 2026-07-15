# graph-mint handoff

Last updated: 2026-07-09

## 1) Repo purpose (current vision)

`graph-mint` is a graph-first workflow verifier/simulator for agent systems.

Core product direction:
- define workflows as graph + state schema
- run static structural checks before runtime
- run deterministic simulation (mocked behavior)
- evaluate workflow contracts/policies over traces
- move toward disprover-style counterexample finding
- eventually support import/export adapters for major agent frameworks

Important scope boundary:
- this is **not** proving LLM semantic correctness
- this is primarily structural + state-flow + contract safety at workflow level

---

## 2) Current repository state

Project is still small and test-driven.

### Key folders/files
- `src/graph_mint/`
  - `types.py` — IR models (now normalized scaffold)
  - `schemas.py` — graph YAML loading + validation errors
  - `validator.py` — structural + some dataflow static checks
  - `conditions.py` — safe condition evaluator (AST subset)
  - `simulator.py` — deterministic simulator + trace model
  - `scenarios.py` — scenario schema/loading/input coercion
  - `contracts.py` — contract schema/loading/reference lint
  - `trace_analyzer.py` — derived trace facts
  - `contract_evaluator.py` — trace-level contract evaluation
  - `cli.py` — commands: validate / simulate / run
  - `exporters/` — currently stubs
- `examples/`
  - `data_pipeline_v1.yaml`
  - `github_issue_triage/graph.yaml`
  - `github_issue_triage/scenarios.yaml`
  - `github_issue_triage/contracts.yaml`
  - `github_issue_triage/broken/*.yaml`
- `docs/next-steps.md` — current roadmap/status

Test status at handoff:
- `pytest -q` => **71 passed**

---

## 3) What is built now

## 3.1 IR (types) — Pass A scaffold implemented

In `src/graph_mint/types.py`:

Added normalized scaffolding while keeping backward compatibility:
- `NodeKind`: `entry | exit | step | router | human_gate | subgraph`
- `EdgeKind`: `unconditional | conditional | fallback | loop | call | return`
- `NodeRole`
- graph/node/edge metadata models
- `annotations` and `overrides` on graph/node/edge
- node fields: `normalized_kind`, `role`, `tags`, `capabilities`
- edge field: canonical `kind`
- aliases/properties: `entry_node`, `exit_nodes`

Compatibility choice:
- legacy `NodeSpec.kind: str` still allowed (intentional)

## 3.2 Structural validator — expanded static checks

In `src/graph_mint/validator.py`, static structural layer now includes:

Identity/reference checks:
- `ENTRY_POINT_UNKNOWN`
- `DUPLICATE_NODE_IDS`
- `DUPLICATE_EDGE_IDS`
- `UNKNOWN_EDGE_SOURCE`
- `UNKNOWN_EDGE_TARGET`

Node/state declaration checks:
- `UNDECLARED_READ`
- `UNDECLARED_WRITE`
- `NO_MOCK_OUTPUTS`
- `MISSING_NORMALIZED_KIND` (warning)

Entry/exit/terminal semantics:
- `ENTRY_KIND_MISMATCH`
- `MULTIPLE_ENTRY_NODES` (warning)
- `EXIT_NODE_NOT_TERMINAL`
- `TERMINAL_KIND_MISMATCH`
- `TERMINAL_NODES_EMPTY`
- `DUPLICATE_TERMINAL_IDS`
- `TERMINAL_HAS_OUTGOING_EDGES`

Topology checks:
- `UNREACHABLE_NODES` (warning)
- `TERMINAL_UNREACHABLE`
- `DEAD_END`
- `NO_EXIT_PATH`
- `CYCLE_DETECTED` (error/warning based on `allow_cycles`)

Routing checks:
- `EDGE_KIND_CONDITION_MISMATCH`
- `ROUTER_NO_EDGES`
- `ROUTER_EDGE_NOT_CONDITIONAL`
- `ROUTER_MULTIPLE_FALLBACKS`
- `ROUTER_FALLBACK_PRIORITY` (warning)
- `PRIORITY_AMBIGUITY`

Dataflow heuristic check retained:
- `READ_BEFORE_WRITE` (conservative warning)

## 3.3 Witness normalization (structural findings)

Witness details now standardized with explicit witness types:
- `witness_type: path`
- `witness_type: edge_set`
- `witness_type: id_set`
- `witness_type: node_set`

Path witnesses include:
- `entry_node`
- `path_nodes`
- `path_edges`
- issue-specific fields (`stuck_node`, `target_node`, etc.)

Normalized witness support implemented for:
- `DEAD_END`
- `NO_EXIT_PATH`
- `TERMINAL_UNREACHABLE`
- `TERMINAL_HAS_OUTGOING_EDGES`
- router codes (`ROUTER_NO_EDGES`, `ROUTER_EDGE_NOT_CONDITIONAL`, `ROUTER_MULTIPLE_FALLBACKS`, `ROUTER_FALLBACK_PRIORITY`)
- `PRIORITY_AMBIGUITY`
- `UNREACHABLE_NODES`
- `CYCLE_DETECTED`
- duplicate ID/terminal codes

## 3.4 Simulation + scenarios

- Deterministic simulator implemented (`GraphSimulator`)
- Safe condition evaluation via constrained AST evaluator
- Supports `on_no_edge_match` (`error`/`end`) and `max_steps`
- Scenario runner supports expected failure modes:
  - validation
  - simulation
  - assertion

CLI available:
- `graph-mint validate <graph.yaml>`
- `graph-mint simulate <graph.yaml> --input key=value ...`
- `graph-mint run <graph.yaml> --scenario <name>` / `--all`

## 3.5 Contracts/disprover groundwork

Implemented:
- contract schema + loading
- contract reference lint against graph
- trace facts extraction
- trace-level contract evaluator (subset)

Not yet fully implemented:
- full node contract enforcement (`requires/must_write/must_not_write` coverage incomplete)
- static path checker module
- counterexample finder module
- audit CLI command

## 3.6 Examples updated to new IR scaffold

Updated with normalized fields (`metadata`, `normalized_kind`, edge `kind`, role/tags where useful):
- `examples/data_pipeline_v1.yaml`
- `examples/github_issue_triage/graph.yaml`
- broken fixtures in `examples/github_issue_triage/broken/`

---

## 4) What is NOT built yet

Major missing product pieces:
- no import adapters yet (LangGraph/ADK/CrewAI)
- exporter modules are placeholders
- no `graph-mint audit` command
- no machine-readable JSON report format for full pipeline
- no counterexample finder (bounded input enumeration + shrinking)
- no full policy DSL/automaton static verifier
- no runtime monitor bridge

---

## 5) Vision and direction (agreed trajectory)

Near-term:
1. keep strengthening structural verifier (stable code taxonomy + witness outputs)
2. add runner/report core abstractions (reduce CLI orchestration coupling)
3. add `audit` command
4. complete contract evaluation and add disprover/counterexample finder
5. add JSON report outputs for CI

Then:
6. build import adapters (LangGraph first, then ADK, then CrewAI)
7. support override/annotation workflows for lossy mappings
8. eventually add richer static policy verification and runtime bridge

Key product wedge:
- “workflow contract auditing and falsification” for structured agent workflows
- not a generic LLM semantic verifier

---

## 6) Important caveat for next agent

Structural checks are framework-agnostic **after** graph is mapped into IR.

Cross-framework trust depends on adapter quality:
- robust canonical mapping is achievable
- perfect 1:1 semantic equivalence is often not
- adapters should expose supported subset + explicit loss/uncertainty metadata

Do not assume importer perfection; design for explainability and overrides.

---

## 7) Recommended first actions for a new agent

1. Read in order:
   - `README.md`
   - `docs/next-steps.md`
   - `docs/disprover-design.md`
   - `src/graph_mint/types.py`
   - `src/graph_mint/validator.py`
   - `tests/test_validator.py`

2. Run tests:
```bash
pytest -q
```

3. If adding features, keep these constraints:
- maintain stable validation codes
- preserve witness shape consistency
- add tests for every new code/witness
- avoid breaking existing example fixtures unless intentionally migrating schema

---

## 8) Definition of “good change” in this repo

A good PR should include:
- clear code-path changes
- fixture/example update (if schema touched)
- validator/simulator/contract tests
- no hidden behavior changes in CLI without tests
- explicit note in `docs/next-steps.md`

This repo is still early-stage: simplicity + test clarity beats abstraction-heavy refactors.
