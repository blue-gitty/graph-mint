from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .simulator import SimulationResult


@dataclass
class TraceFacts:
    """Derived facts from a simulation trace for contract evaluation."""

    node_ids: list[str]
    visited: set[str]
    first_index: dict[str, int]
    final_state: dict[str, Any]
    ended_at: str
    success: bool
    updates_by_node: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_result(cls, result: SimulationResult) -> TraceFacts:
        node_ids = [step.node_id for step in result.trace]
        first_index: dict[str, int] = {}
        updates_by_node: dict[str, dict[str, Any]] = {}
        for index, step in enumerate(result.trace):
            if step.node_id not in first_index:
                first_index[step.node_id] = index
            if step.updates:
                updates_by_node[step.node_id] = step.updates
        return cls(
            node_ids=node_ids,
            visited=set(node_ids),
            first_index=first_index,
            final_state=dict(result.final_state),
            ended_at=result.ended_at,
            success=result.success,
            updates_by_node=updates_by_node,
        )

    def visited_before(self, earlier: str, later: str) -> bool:
        if earlier not in self.first_index:
            return False
        if later not in self.first_index:
            return later not in self.visited and earlier in self.visited
        return self.first_index[earlier] < self.first_index[later]

    def evaluation_state(self) -> dict[str, Any]:
        """Final state plus simulation metadata for invariant and policy checks."""
        return {**self.final_state, "ended_at": self.ended_at}
