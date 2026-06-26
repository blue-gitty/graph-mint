# GitHub Issue Triage Demo

Token-free sandbox for a maintainer triage agent. The graph models how a GitHub
issue moves through classification, labeling, and draft follow-up without
calling an LLM or the GitHub API.

## Files

- `graph.yaml` - workflow graph
- `scenarios.yaml` - named passing and expected-failure workflow runs
- `broken/` - intentionally broken graph fixtures used by debugging scenarios

## Quick start

```bash
pip install -e .[dev]

# Structural check (no LLM, no GitHub)
graph-mint validate examples/github_issue_triage/graph.yaml

# Single sandbox run
graph-mint simulate examples/github_issue_triage/graph.yaml \
  --input issue_text="App crashes when uploading PNG" \
  --input ticket_type=bug \
  --input has_repro=false \
  --input has_expected_vs_actual=false

# Named scenario with assertions
graph-mint run examples/github_issue_triage/graph.yaml --scenario bug_missing_repro

# Full suite: happy paths plus expected validation/simulation/assertion failures
graph-mint run examples/github_issue_triage/graph.yaml --all
```

## Workflow Evidence

The passing scenarios cover complete and incomplete bugs, scoped and vague
feature requests, how-to questions, and unclear issues that need clarification.
Each asserts a deterministic trace and key final state values.

The expected-failure scenarios are debugging artifacts. They prove the runner can
surface validation failures (`PRIORITY_AMBIGUITY`, `UNDECLARED_READ`), simulation
failures (`No edge matched`, `MAX_STEPS`), and assertion regressions for wrong
state or wrong trace expectations.

## Sandbox Pattern

Production: `classify_ticket` is an LLM node that writes `ticket_type`.

Sandbox: inject `ticket_type` and field flags like `has_repro` via `--input` to
simulate classifier and field-check outputs deterministically. The graph
structure and branching rules are what you validate before spending tokens.
