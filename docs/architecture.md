# graph-mint architecture

## V1 boundaries

Build these in order:
1. Parser + pydantic models
2. Structural validator
3. Deterministic simulator
4. Trace model
5. Exporter adapters

## Core modules

- `types.py`: DSL models
- `schemas.py`: file loading
- `validator.py`: semantic validation
- `simulator.py`: dry-run execution engine
- `cli.py`: local developer interface
- `exporters/`: target framework adapters

## Non-goals for first pass

- visual editor
- real LLM runtime execution
- sandbox orchestration
- API twins / Arga-style connectors
