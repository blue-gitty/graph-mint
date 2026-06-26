# Examples

This directory contains token-free graph specs and scenario suites you can run
locally while designing workflows.

## GitHub Issue Triage

The bundled GitHub issue triage demo lives in `github_issue_triage/`.

Files:

- `github_issue_triage/graph.yaml` - full workflow graph
- `github_issue_triage/scenarios.yaml` - passing and expected-failure scenario suite
- `github_issue_triage/broken/` - intentionally broken fixtures for workflow debugging

Quick start:

```bash
graph-mint validate examples/github_issue_triage/graph.yaml
graph-mint simulate examples/github_issue_triage/graph.yaml \
  --input issue_text="App crashes when uploading PNG" \
  --input ticket_type=bug \
  --input has_repro=false \
  --input has_expected_vs_actual=false
graph-mint run examples/github_issue_triage/graph.yaml --all
```

The suite includes happy paths for bugs, feature requests, questions, and unclear
issues. It also includes expected validation, simulation, and assertion failures
so the scenario system demonstrates workflow debugging, not only successful
runs.

See `github_issue_triage/README.md` for the full demo walkthrough.
