# Disprover Design: ContractEvaluator + CounterexampleFinder

Phase 1 built contract **linting** — schema, references, duplicate IDs. That is necessary but not sufficient.

Phase 2 onward builds a **disprover**: given workflow laws, try to break them and return the shortest witness trace.

## Core Principle

Contracts are **laws**, not expected outputs.

| Kind | Example | Tautological? | Keep? |
|------|---------|---------------|-------|
| Node mock echo | `apply_bug_label.must_write.applied_label = bug` | Yes — checks scripted mock | Deprioritize |
| Terminal invariant | All successful `END` paths have non-null `final_status` | No — can fail on unlisted paths | Yes |
| Path policy | Bug paths ending at `END` must visit `ask_for_missing_bug_info` OR `finalize_triaged_bug` | No — architecture property | Yes |
| Ordering policy | No label node before `classify_ticket` | No — bypass detection | Yes |
| Gate requirement | `finalize_triaged_bug` unreachable unless repro fields are non-null | No — missing gate discovery | Yes |

The product value is falsification: one counterexample beats a hundred green scenario checks.

## Architecture

```
WorkflowContract (laws)
        │
        ├─► ContractReferenceValidator   [Phase 1, done]
        │
        ├─► StaticPathChecker            [Phase 2b]
        │       graph topology policies without simulation
        │
        └─► CounterexampleFinder         [Phase 2a + 2c]
                │
                ├─ InputEnumerator  → many SimulationResults
                │
                ├─ ContractEvaluator.evaluate_trace(result) → violations
                │
                └─ WitnessShrinker  → minimal inputs + trace
```

Three evaluation modes, in order of build:

1. **Trace evaluation** — given one simulation, check whether it violates a law.
2. **Exhaustive search** — enumerate bounded input combinations, collect violations.
3. **Static path check** — inspect graph structure for policies that do not require state.

Mutation testing comes in Phase 4 as a meta-check that the disprover actually catches regressions.

## Module Layout

```
src/graph_mint/
  contracts.py              # models + load + reference lint [done]
  trace_analyzer.py         # TraceFacts from SimulationResult
  contract_evaluator.py     # evaluate laws over one trace
  counterexample_finder.py  # enumerate inputs, shrink witnesses
  static_path_checker.py    # topology-only policy checks
```

## TraceAnalyzer

Derive queryable facts from `SimulationResult` without re-running simulation.

```python
@dataclass
class TraceFacts:
    node_ids: list[str]                    # ordered visit list
    visited: set[str]
    first_index: dict[str, int]            # node_id -> first step index
    final_state: dict[str, Any]
    ended_at: str
    success: bool
    updates_by_node: dict[str, dict[str, Any]]

    def visited_before(self, a: str, b: str) -> bool:
        if a not in self.first_index or b not in self.first_index:
            return False
        return self.first_index[a] < self.first_index[b]

    def evaluation_state(self) -> dict[str, Any]:
        """Final state plus simulation metadata for invariant checks."""
        return {**self.final_state, "ended_at": self.ended_at}
```

V1 uses final-state + visit order only. Phase 4 adds per-step `state_before` / `state_after` on `TraceStep`.

## ContractEvaluator

Evaluates **laws** over a single trace. Does not generate inputs.

```python
class ContractEvaluator:
    def evaluate_trace(
        self,
        contract: WorkflowContract,
        facts: TraceFacts,
        *,
        inputs: dict[str, Any] | None = None,
    ) -> list[ContractViolation]:
        ...

    def evaluate_all_traces(
        self,
        contract: WorkflowContract,
        results: list[tuple[dict[str, Any], SimulationResult]],
    ) -> list[ContractViolation]:
        ...
```

### What it evaluates (Phase 2)

**Invariants** (`scope: terminal` only in V1):

- If all `when` assertions hold on `evaluation_state()`, all `assert` clauses must hold.
- Example: `successful_paths_have_final_status` fires when `ended_at == END` and `final_status` is null.

**Path policies**:

| Policy field | Check |
|--------------|-------|
| `when.reaches` | If target node is visited, apply rules |
| `when.ends_at` | If terminal matches, apply rules |
| `when.state` | If final state matches selector, apply rules |
| `must_visit` | Every listed node must appear in trace |
| `must_visit_one_of` | At least one listed node must appear |
| `ordered.before` + `ordered.after_any` | If any `after_any` visited, `before` must appear earlier |

**Gate requirements** (dynamic half only in Phase 2):

- If trace reaches a `required_before` node without visiting `gate_node` first → violation.
- Static half (gate node missing from graph) stays in reference linting.

### What it does NOT evaluate in Phase 2

- `NodeContract.must_write` — tautological against mocks.
- `NodeContract.requires` at node execution time — deferred until per-step state exists.
- Full symbolic proof over all paths — Phase 2b static checker handles a subset.

### Violation shape

Every violation must include a **witness**:

```python
ContractViolation(
    code="POLICY_VIOLATION",
    level="error",
    message="Bug path reached END without visiting ask_for_missing_bug_info or finalize_triaged_bug",
    contract_id="bug_terminal_path_shape",
    trace=["ticket_intake", "classify_ticket", "apply_bug_label", "END"],
    state_key="final_status",
    suggestion="Add routing from apply_bug_label that handles incomplete bug fields",
)
```

Optional `inputs` field (add in Phase 2):

```python
inputs: dict[str, Any] | None = None  # counterexample seed
```

## CounterexampleFinder

The disprover entry point for dynamic checks.

```python
@dataclass
class SearchConfig:
    max_cases: int = 256
    required_inputs: list[str] = field(default_factory=lambda: ["issue_text", "ticket_type"])

@dataclass
class Counterexample:
    contract_id: str
    inputs: dict[str, Any]
    trace: list[str]
    final_state: dict[str, Any]
    violation: ContractViolation

class CounterexampleFinder:
    def __init__(self, graph: GraphSpec, contract: WorkflowContract):
        self.graph = graph
        self.contract = contract
        self.simulator = GraphSimulator(graph)
        self.evaluator = ContractEvaluator()

    def find_violations(self, config: SearchConfig | None = None) -> list[Counterexample]:
        ...
```

### Input enumeration (Phase 2c)

For GitHub triage, route-driving inputs are small and enumerable:

| Field | Domain |
|-------|--------|
| `ticket_type` | `bug`, `feature_request`, `question`, `unknown` |
| `has_repro` | `true`, `false`, `null` |
| `has_expected_vs_actual` | `true`, `false`, `null` |
| `has_use_case` | `true`, `false`, `null` |

`issue_text` is fixed to a non-empty placeholder — it does not affect routing today.

That yields 4 × 3 × 3 × 3 = **108 cases**. Well within exhaustive search for V1.

Algorithm:

```
for inputs in enumerate_inputs(graph, contract):
    result = simulator.simulate(inputs)
    if not result.success:
        continue  # simulation failures are a different class
    facts = TraceFacts.from_result(result)
    for violation in evaluator.evaluate_trace(contract, facts, inputs=inputs):
        yield Counterexample(...)
```

### Witness shrinking (Phase 2c, minimal)

After a violation is found, shrink inputs:

1. Drop optional keys not in `SearchConfig.required_inputs`.
2. For nullable booleans, try replacing `true`/`false` with `null`.
3. Keep the smallest input dict that still reproduces the same `contract_id` violation.

No Hypothesis dependency in V1 — hand-rolled shrinker over a tiny discrete space.

### Expected GitHub triage counterexamples

| Law | Counterexample inputs | Witness trace | Finding |
|-----|----------------------|---------------|---------|
| `successful_paths_have_final_status` | `ticket_type=feature_request`, `has_use_case=true` | `... → apply_feature_label → END` | Feature path terminates without final status |
| `bug_terminal_path_shape` | (none expected if graph is correct) | — | Policy holds |
| `labels_after_classification` | (none expected) | — | Classification always precedes labels |
| `bug_finalize_requires_gate` | `ticket_type=bug`, repro fields true | includes `check_bug_fields` | Policy holds on complete bug |
| Gate `check_feature_scope` missing | N/A — caught by reference lint | — | Missing gate node |

The anchor finding: **`feature_complete` is a counterexample the scenario suite currently accepts**. The disprover should flag it without anyone writing that scenario.

## StaticPathChecker

Some laws are purely topological. Checking them on every simulated trace is wasteful; checking them once on the graph is stronger.

```python
class StaticPathChecker:
    def check(self, graph: GraphSpec, contract: WorkflowContract) -> list[ContractViolation]:
        ...
```

### Phase 2b checks

**must_visit on `when.reaches` (static)**:

- For policy `bug_finalize_requires_gate`: every path from `entry_point` to `finalize_triaged_bug` must pass through `check_bug_fields`.
- Implementation: DFS from entry, track whether `check_bug_fields` was seen on current path. If `finalize_triaged_bug` is reached without it → static violation with witness path.

**ordered policy (static)**:

- For `labels_after_classification`: enumerate paths to `END`. If any path lists an `after_any` node before `before` → violation with that node sequence.

**Limitation**: static checker ignores edge conditions. A path may exist in the graph but be unreachable under all inputs. That is acceptable for V1 — false positives are warnings, not errors. Dynamic search confirms reachability.

```python
ContractViolation(
    code="STATIC_PATH_VIOLATION",
    level="warning",  # may be unreachable under conditions
    message="Graph contains path to finalize_triaged_bug that bypasses check_bug_fields",
    contract_id="bug_finalize_requires_gate",
    trace=["ticket_intake", "classify_ticket", "apply_bug_label", "finalize_triaged_bug"],
    suggestion="Verify edge conditions; if reachable, add gate enforcement",
)
```

## Mutation Testing (Phase 4)

Prove the disprover is not an answer key by breaking the graph and expecting violations.

```python
@dataclass
class GraphMutation:
    id: str
    description: str
    apply: Callable[[GraphSpec], GraphSpec]

MUTATIONS = [
    GraphMutation("remove_bug_gate_edge", "Skip check_bug_fields", ...),
    GraphMutation("swap_label_order", "Route classify after apply_bug_label", ...),
    GraphMutation("drop_final_status_write", "Remove final_status from terminalizing nodes", ...),
]
```

Test harness:

```
for mutation in MUTATIONS:
    mutated = mutation.apply(base_graph)
    violations = CounterexampleFinder(mutated, contract).find_violations()
    assert any(v.contract_id == mutation.expected_contract_id for v in violations), \
        f"Disprover missed mutation {mutation.id}"
```

If a mutation does not trigger a violation, either the law is too weak or the disprover has a blind spot.

## Contract File Guidance (revised)

Split laws into tiers:

```yaml
# Tier 1 — disprover laws (write these first)
invariants: [...]
path_policies: [...]
gate_requirements: [...]

# Tier 2 — documentation / future runtime checks (optional, not evaluated in Phase 2)
node_contracts: [...]
```

For GitHub triage, Tier 1 already exists in `contracts.yaml`. Tier 2 node contracts remain as documentation until per-step state evaluation exists.

Remove or stop evaluating node `must_write` in the disprover loop. Keep them in YAML only if they document intent for humans or future live-runtime adapters.

## CLI Surface (Phase 3)

```bash
graph-mint audit examples/github_issue_triage/graph.yaml
```

Output sections:

```
STRUCTURE     — GraphValidator
CONTRACT LINT — validate_contract_references
STATIC PATHS  — StaticPathChecker (warnings + witness paths)
DISPROVE      — CounterexampleFinder (errors + witness inputs/traces)
SCENARIOS     — existing scenario runner (examples, not laws)
```

Exit code 1 when DISPROVE has errors. STATIC PATH warnings alone do not fail unless `--strict`.

Example DISPROVE output:

```
DISPROVE
  FAIL successful_paths_have_final_status
       inputs: ticket_type=feature_request has_use_case=true
       trace: ticket_intake -> classify_ticket -> apply_feature_label -> END
       final_status: null
       suggestion: add finalize_triaged_feature or write final_status in apply_feature_label branch
```

## Phase Mapping (revised)

| Phase | Deliverable | Anti-tautology mechanism |
|-------|-------------|--------------------------|
| 1 | Contract lint | Done |
| 2a | TraceAnalyzer + ContractEvaluator | Laws over traces, not mock echoes |
| 2b | StaticPathChecker | All-path topology checks |
| 2c | CounterexampleFinder + shrinker | Enumerate inputs, witness traces |
| 3 | `graph-mint audit` CLI | DISPROVE section |
| 4 | Mutation testing + guaranteed-read analysis | Prove disprover catches breaks |
| 5 | JSON reports + CI | |

## First Implementation PR (Phase 2a)

Smallest useful slice:

1. `TraceFacts.from_result(SimulationResult)`
2. `ContractEvaluator.evaluate_trace` for terminal invariants + `must_visit` / `must_visit_one_of` / `ordered`
3. Unit test: manually simulate `feature_complete` inputs, assert `successful_paths_have_final_status` violation with witness trace
4. Do **not** wire CLI yet

Second PR (Phase 2c):

1. `InputEnumerator` for GitHub triage domains
2. `CounterexampleFinder.find_violations`
3. Integration test: finder discovers `feature_complete` violation without referencing that scenario name

Third PR (Phase 2b):

1. `StaticPathChecker` for `must_visit` on `when.reaches`
2. Warning-level violations for condition-guarded paths

## Non-Goals (unchanged)

- LLM semantic verification
- Symbolic condition solving
- Live GitHub/tool execution
- UI

The disprover operates on the graph model and mocked routing. That is enough to catch missing gates, unsafe bypasses, and incomplete terminal contracts before real agents are wired.
