from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .conditions import evaluate_condition
from .scenarios import coerce_inputs
from .types import GraphSpec, MockOutput


@dataclass
class TraceStep:
    step: int
    node_id: str
    updates: dict[str, Any] = field(default_factory=dict)
    next_node: str | None = None
    edge_id: str | None = None


@dataclass
class SimulationResult:
    final_state: dict[str, Any]
    trace: list[TraceStep]
    ended_at: str
    success: bool


class GraphSimulator:
    def __init__(self, graph: GraphSpec):
        self.graph = graph
        self.nodes = {n.id: n for n in graph.nodes}
        self.edges = sorted(graph.edges, key=lambda e: (e.source, e.priority))

    def _initial_state(self, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        state = {k: v.default for k, v in self.graph.state_schema.items()}
        state.update(overrides or {})
        return state

    def _condition_holds(self, condition: str, state: dict[str, Any]) -> bool:
        return evaluate_condition(condition, state)

    def _select_output(self, outputs: list[MockOutput]) -> MockOutput | None:
        # Deterministic selection. For "deterministic" branch_mode we take the
        # first declared mock output. "weighted_random" is intentionally resolved
        # deterministically (highest weight, first on ties) so simulations stay
        # reproducible until real sampling is implemented.
        if not outputs:
            return None
        mode = self.graph.execution.branch_mode
        if mode == 'deterministic':
            return outputs[0]
        if mode == 'weighted_random':
            return max(outputs, key=lambda o: o.weight)
        raise NotImplementedError(f"unsupported branch_mode '{mode}'")

    def simulate(self, inputs: dict[str, Any] | None = None) -> SimulationResult:
        state = self._initial_state(coerce_inputs(self.graph, inputs or {}))
        trace: list[TraceStep] = []
        current = self.graph.entry_point
        step = 0

        while step < self.graph.execution.max_steps:
            if current in self.graph.terminal_nodes:
                return SimulationResult(state, trace, current, True)

            node = self.nodes[current]
            output = self._select_output(node.behavior.mock_outputs)
            updates = output.state_updates if output else {}
            state.update(updates)

            next_node = None
            edge_id = None
            for edge in [e for e in self.graph.edges if e.source == current]:
                if self._condition_holds(edge.condition, state):
                    next_node = edge.target
                    edge_id = edge.id
                    break

            trace.append(
                TraceStep(
                    step=step,
                    node_id=current,
                    updates=updates,
                    next_node=next_node,
                    edge_id=edge_id,
                )
            )

            if next_node is None:
                if self.graph.execution.on_no_edge_match == 'end':
                    return SimulationResult(state, trace, 'NO_EDGE_MATCH', False)
                raise RuntimeError(f'No edge matched from node {current}')

            current = next_node
            step += 1

        return SimulationResult(state, trace, 'MAX_STEPS', False)
