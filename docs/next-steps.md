 ### Not real yet / incomplete

 - IR is not yet truly canonical
     - NodeSpec.kind is just str
     - no normalized NodeKind, EdgeKind
     - no tags, capabilities, metadata.source_framework
     - still closer to hand-authored YAML than a stable cross-framework IR
 - Validator is good but incomplete
     - no explicit dead-end check
     - no explicit reverse reachability / no-exit-path per reachable node
     - no router-shape checks because router semantics aren’t normalized yet
     - no witness paths for structural failures
 - Contracts are only half-real
     - models are richer than evaluator
     - NodeContract.must_write, requires, etc. are mostly not evaluated
     - no static path checker
     - no counterexample finder
 - No audit product surface yet
     - no graph-mint audit
     - no JSON reports
     - no unified machine-readable violation format across validate/run/contracts
 - Adapters are basically not started
     - exporters are stubs
     - importers don’t exist
 - No real policy DSL yet
     - current contract checks are custom, not a general policy engine

 ────────────────────────────────────────────────────────────────────────────────

 My honest assessment of the codebase

 It’s a solid prototype with good bones.

 But the current product is still mostly:

 │ YAML graph validator + deterministic simulator + scenario runner + early contract
 │ evaluator

 It is not yet:

 │ a production-grade workflow contract auditor / verifier / adapter layer

 That means your roadmap should be re-based from actual code, not from a blank slate.

 ────────────────────────────────────────────────────────────────────────────────

 Rebased roadmap: P0 → P3 from current reality

 P0 — Finish the foundation you already have

 This is not “start from zero.” It’s “make the current core stable and canonical.”

 ### 1. Canonical IR v0.2

 Must do next. This is the biggest structural gap.

 Add/fix:
 - strict NodeKind enum
     - entry | exit | step | router | human_gate | subgraph
 - strict EdgeKind or at least explicit conditional/default semantics
 - tags
 - capabilities
 - metadata.source_framework
 - optional annotations / overrides bucket

 Why: right now the IR is usable internally, but not strong enough to be the
 cross-framework center of the product.

 ### 2. Complete structural validation

 Add:
 - dead-end detection
 - reverse reachability to exits / no-exit-path
 - router outgoing-edge shape checks
 - better deterministic routing checks
 - witness path for every structural issue

 Why: this is the first thing users will trust or not trust.

 ### 3. Stabilize failure taxonomy

 Right now some failures are codes, some are string-matched messages.

 Make stable result objects/codes for:
 - validation
 - simulation
 - assertion
 - contract violations

 Especially fix:
 - No edge matched currently relies on exception text
 - assertion matching is substring-based in CLI flows

 ### 4. Extract runner/report core from CLI

 cli.py is carrying too much orchestration logic.

 Create a runner/report layer so:
 - CLI
 - JSON reports
 - future audit command
   all share the same result model.

 ────────────────────────────────────────────────────────────────────────────────

 P1 — Make it actually useful

 This is where the product starts to feel real.

 ### 1. Finish contract evaluation

 You already have the schema; now make it real.

 Add:
 - evaluate NodeContract.requires
 - evaluate must_write where meaningful
 - evaluate must_not_write
 - clearer distinction:
     - reference lint
     - trace checks
     - static checks

 ### 2. Add graph-mint audit

 This is the missing product command.

 Should include:
 - STRUCTURE
 - CONTRACT LINT
 - DISPROVE / CONTRACT CHECKS
 - SCENARIOS
 - SUMMARY

 This is more important than exporters right now.

 ### 3. Counterexample finder

 This is the best next wedge.

 You already have:
 - simulator
 - contracts
 - trace facts

 So add:
 - bounded input enumeration
 - violation search
 - witness shrinking

 This is the point where graph-mint stops being “test runner with contracts” and becomes
 actually differentiated.

 ### 4. JSON report output

 Must include:
 - validation issues
 - scenario outcomes
 - contract violations
 - witness traces
 - inputs for counterexamples

 This is important for CI and real usage.

 ────────────────────────────────────────────────────────────────────────────────

 P2 — Make it strong and marketable

 After audit/disprover exists.

 ### 1. Stronger dataflow checks

 Add:
 - guaranteed read availability
 - required write dominance
 - unsafe overwrite detection
 - path-sensitive field availability

 This is one of your strongest practical differentiators.

 ### 2. Static path checker

 Do the topology-only contract checks:
 - any path to X must pass G
 - ordering constraints
 - maybe warning-level reachability proofs

 This complements dynamic counterexample search well.

 ### 3. Adapter/import layer

 Start with import, not export.

 Priority:
 1. LangGraph → IR
 2. ADK → IR
 3. CrewAI → IR

 Why: import + verify is more useful than export right now.

 ### 4. Override/annotation system

 Needed because framework extraction will be messy.

 Support:
 - node kind override
 - human gate marking
 - sensitive tool marking
 - capability override
 - contract augmentation

 ────────────────────────────────────────────────────────────────────────────────

 P3 — Expansion

 Later, not now.

 ### 1. Policy DSL / graph × automaton static verification

 Only do this after:
 - IR is stable
 - contracts are stable
 - audit exists
 - counterexample workflow exists

 ### 2. Runtime event monitoring

 Useful later as a bridge to production traces.

 ### 3. Export adapters

 Still useful, but honestly less core than verification/audit.
 Best-effort only.

 ### 4. Visual layer / diffing / re-verification

 All nice, none urgent.