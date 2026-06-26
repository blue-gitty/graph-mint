# graph-mint

Graph-first simulation and validation engine for agentic workflows.

## Vision

`graph-mint` validates workflow structure before any LLM call is made.
It treats workflow design as a graph + state problem:
- define state schema
- define nodes and edges
- run deterministic simulations
- detect structural issues early
- export validated graphs to runtime frameworks later

## V1 scope

- YAML graph spec
- Schema + semantic validation
- Deterministic simulation with mock outputs
- Execution traces
- Structural analysis: unreachable nodes, read-before-write, missing terminal paths, cycles
- Exporter stubs for LangGraph and Google ADK

## Suggested local workflow

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
pytest
python -m graph_mint.cli validate examples/data_pipeline_v1.yaml
python -m graph_mint.cli simulate examples/data_pipeline_v1.yaml --input raw_data=sample
```

## First demo: GitHub issue triage

See [examples/README.md](examples/README.md) for the full walkthrough.

```bash
graph-mint validate examples/github_issue_triage/graph.yaml
graph-mint run examples/github_issue_triage/graph.yaml --all
```
