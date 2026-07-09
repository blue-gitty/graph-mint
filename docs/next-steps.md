# next steps (live status)

This file tracks the execution roadmap against the current codebase.

## Current status snapshot

## ✅ Completed recently

### IR normalization (Pass A scaffold)
- Added canonical IR scaffolding in `src/graph_mint/types.py`:
  - `NodeKind` (`entry | exit | step | router | human_gate | subgraph`)
  - `EdgeKind` (`unconditional | conditional | fallback | loop | call | return`)
  - `NodeRole`
  - `metadata`, `annotations`, `overrides` fields at graph/node/edge levels
  - `normalized_kind` on nodes and `kind` on edges (canonical edge kind field)
- Preserved backward compatibility:
  - legacy `NodeSpec.kind: str` still accepted
  - existing fixtures and tests remain green

### Structural validation (Pass B, partial-first then expanded)
Implemented static structural checks (framework-agnostic topology layer):
- duplicate IDs
  - `DUPLICATE_NODE_IDS`
  - `DUPLICATE_EDGE_IDS`
  - `DUPLICATE_TERMINAL_IDS`
- entry/exit integrity
  - `ENTRY_POINT_UNKNOWN`
  - `ENTRY_KIND_MISMATCH`
  - `MULTIPLE_ENTRY_NODES`
  - `EXIT_NODE_NOT_TERMINAL`
  - `TERMINAL_KIND_MISMATCH`
  - `TERMINAL_NODES_EMPTY`
  - `TERMINAL_HAS_OUTGOING_EDGES`
- graph topology
  - `UNREACHABLE_NODES`
  - `TERMINAL_UNREACHABLE`
  - `DEAD_END`
  - `NO_EXIT_PATH`
  - `CYCLE_DETECTED`
- routing checks
  - `PRIORITY_AMBIGUITY`
  - `ROUTER_NO_EDGES`
  - `ROUTER_EDGE_NOT_CONDITIONAL`
  - `ROUTER_MULTIPLE_FALLBACKS`
  - `ROUTER_FALLBACK_PRIORITY`
  - `EDGE_KIND_CONDITION_MISMATCH`
- existing dataflow checks retained:
  - `UNDECLARED_READ`
  - `UNDECLARED_WRITE`
  - `READ_BEFORE_WRITE`

### Witness normalization (implemented)
Normalized witness outputs for structural findings using consistent shapes:
- `witness_type: path` with `entry_node`, `path_nodes`, `path_edges`, plus context fields
- `witness_type: edge_set`
- `witness_type: id_set`
- `witness_type: node_set`

Witness-enabled codes include:
- `DEAD_END`, `NO_EXIT_PATH`, `TERMINAL_UNREACHABLE`
- `TERMINAL_HAS_OUTGOING_EDGES`
- `ROUTER_NO_EDGES`, `ROUTER_EDGE_NOT_CONDITIONAL`, `ROUTER_MULTIPLE_FALLBACKS`, `ROUTER_FALLBACK_PRIORITY`
- `PRIORITY_AMBIGUITY`
- `UNREACHABLE_NODES`
- `CYCLE_DETECTED`
- `DUPLICATE_NODE_IDS`, `DUPLICATE_EDGE_IDS`, `DUPLICATE_TERMINAL_IDS`

### Examples updated to normalized IR fields
Updated examples to include new IR scaffold fields (`metadata`, `normalized_kind`, edge `kind`, roles/tags where useful):
- `examples/data_pipeline_v1.yaml`
- `examples/github_issue_triage/graph.yaml`
- `examples/github_issue_triage/broken/*.yaml`

### Test status
- `pytest` currently green
- 71 tests passing

### Failure/report foundation hardening
- Replaced scenario string-matching failure expectations with stable issue codes
- Added a shared issue envelope across validation, simulation, assertion, and contract findings
- Simulator failures now return structured issues (`SIMULATION_NO_EDGE_MATCH`, `SIMULATION_MAX_STEPS`) instead of relying on exception text

---

## ⏭️ Next priorities

## P0 — finish the foundation

### 1) Stabilize failure taxonomy + result model
- Completed:
  - replaced string-matching failure expectations with stable structured failure codes end-to-end
  - unified validation/simulation/assertion/contract issue envelopes

### 2) Extract runner/report layer from `cli.py`
- Completed:
  - moved orchestration logic to reusable `src/graph_mint/runner.py`
  - CLI now acts as a presentation shell over stable execution/report objects

### 3) Structural verifier hardening (remaining)
- Add/expand witness support where still minimal
- Improve edge-case handling for imported graphs (partial/dirty metadata)
- Add strict-vs-compat mode later (deferred by choice)

---

## P1 — make it product-useful

### 1) Add `graph-mint audit`
Sections:
- STRUCTURE
- CONTRACT LINT
- DISPROVE / CONTRACT CHECKS
- SCENARIOS
- SUMMARY

### 2) Complete contract evaluation coverage
- Evaluate `NodeContract.requires`
- Evaluate `must_write` where non-tautological
- Evaluate `must_not_write`
- Keep separation clear: lint vs static checks vs trace checks

### 3) Counterexample finder
- bounded input enumeration
- violation discovery
- witness shrinking

### 4) JSON report output
- machine-readable reports for structure + scenarios + contracts + witnesses

---

## P2 — adapter-aware strength

### 1) Import adapters (priority order)
1. LangGraph → IR
2. Google ADK → IR
3. CrewAI → IR

### 2) Mapping contracts per adapter
For each adapter define:
- supported constructs
- unsupported constructs
- loss annotations (`metadata.import_confidence`, warnings)
- override hooks

### 3) Stronger static dataflow checks
- guaranteed-read analysis
- required-write dominance
- unsafe overwrite detection
- path-sensitive availability

---

## P3 — later expansion

- policy DSL / automaton-style static verification
- runtime event monitor bridge
- export adapters (best-effort)
- cross-framework semantic drift/diff tooling

---

## Important note: generalizability

The structural checks above are intentionally **framework-agnostic** and **lifecycle-agnostic**.
They validate graph deformities in topology/control-flow.

Cross-framework reliability depends on adapter mapping quality (import layer):
- strong canonical mapping is achievable
- perfect 1:1 semantics is not always possible
- therefore adapters must expose explicit loss/uncertainty metadata + overrides
