from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Literal

from .types import GraphSpec


@dataclass
class ValidationIssue:
    code: str
    level: Literal["error", "warning"]
    message: str
    node_id: str | None = None
    state_key: str | None = None
    edge_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        return [issue.message for issue in self.issues if issue.level == "error"]

    @property
    def warnings(self) -> list[str]:
        return [issue.message for issue in self.issues if issue.level == "warning"]

    @property
    def ok(self) -> bool:
        return not any(issue.level == "error" for issue in self.issues)

    def by_code(self, code: str, *, level: Literal["error", "warning"] | None = None) -> list[ValidationIssue]:
        return [
            issue
            for issue in self.issues
            if issue.code == code and (level is None or issue.level == level)
        ]


class GraphValidator:
    def validate(self, graph: GraphSpec) -> ValidationReport:
        report = ValidationReport()
        node_ids = {n.id for n in graph.nodes}
        terminal_ids = set(graph.terminal_nodes)
        state_keys = set(graph.state_schema.keys())

        if graph.entry_point not in node_ids:
            report.issues.append(
                ValidationIssue(
                    code="ENTRY_POINT_UNKNOWN",
                    level="error",
                    message=f"entry_point '{graph.entry_point}' is not a declared node",
                    node_id=graph.entry_point,
                )
            )

        if len(node_ids) != len(graph.nodes):
            report.issues.append(
                ValidationIssue(
                    code="DUPLICATE_NODE_IDS",
                    level="error",
                    message="node ids must be unique",
                )
            )

        edge_ids = [e.id for e in graph.edges]
        if len(set(edge_ids)) != len(edge_ids):
            report.issues.append(
                ValidationIssue(
                    code="DUPLICATE_EDGE_IDS",
                    level="error",
                    message="edge ids must be unique",
                )
            )

        for node in graph.nodes:
            undeclared_reads = sorted(set(node.reads) - state_keys)
            undeclared_writes = sorted(set(node.writes) - state_keys)
            if undeclared_reads:
                report.issues.append(
                    ValidationIssue(
                        code="UNDECLARED_READ",
                        level="error",
                        message=f"node '{node.id}' reads undeclared keys: {undeclared_reads}",
                        node_id=node.id,
                        details={"keys": undeclared_reads},
                    )
                )
            if undeclared_writes:
                report.issues.append(
                    ValidationIssue(
                        code="UNDECLARED_WRITE",
                        level="error",
                        message=f"node '{node.id}' writes undeclared keys: {undeclared_writes}",
                        node_id=node.id,
                        details={"keys": undeclared_writes},
                    )
                )
            if not node.behavior.mock_outputs:
                report.issues.append(
                    ValidationIssue(
                        code="NO_MOCK_OUTPUTS",
                        level="warning",
                        message=f"node '{node.id}' has no mock outputs",
                        node_id=node.id,
                    )
                )

        adjacency = defaultdict(list)
        for edge in graph.edges:
            if edge.source not in node_ids:
                report.issues.append(
                    ValidationIssue(
                        code="UNKNOWN_EDGE_SOURCE",
                        level="error",
                        message=f"edge '{edge.id}' has unknown source '{edge.source}'",
                        edge_id=edge.id,
                        node_id=edge.source,
                    )
                )
            if edge.target not in node_ids and edge.target not in terminal_ids:
                report.issues.append(
                    ValidationIssue(
                        code="UNKNOWN_EDGE_TARGET",
                        level="error",
                        message=f"edge '{edge.id}' has unknown target '{edge.target}'",
                        edge_id=edge.id,
                        node_id=edge.target,
                    )
                )
            adjacency[edge.source].append(edge.target)

        if graph.entry_point in node_ids:
            seen = set()
            q = deque([graph.entry_point])
            while q:
                cur = q.popleft()
                if cur in seen:
                    continue
                seen.add(cur)
                for nxt in adjacency.get(cur, []):
                    q.append(nxt)
            unreachable = sorted(node_ids - seen)
            if unreachable:
                report.issues.append(
                    ValidationIssue(
                        code="UNREACHABLE_NODES",
                        level="warning",
                        message=f"unreachable nodes detected: {unreachable}",
                        details={"nodes": unreachable},
                    )
                )
            if not any(t in seen for t in terminal_ids):
                report.issues.append(
                    ValidationIssue(
                        code="TERMINAL_UNREACHABLE",
                        level="error",
                        message="no terminal node is reachable from entry_point",
                    )
                )

        for key, state_field in graph.state_schema.items():
            if state_field.required_at_start and state_field.default is None:
                report.issues.append(
                    ValidationIssue(
                        code="REQUIRED_AT_START",
                        level="warning",
                        message=f"state key '{key}' must be provided at runtime",
                        state_key=key,
                    )
                )

        self._check_read_before_write(graph, adjacency, node_ids, report)
        self._check_cycles(graph, node_ids, terminal_ids, report)
        self._check_priority_ambiguity(graph, report)

        return report

    def _check_read_before_write(
        self,
        graph: GraphSpec,
        adjacency: dict[str, list[str]],
        node_ids: set[str],
        report: ValidationReport,
    ) -> None:
        # Conservative read-before-write heuristic: for each node we compute the set
        # of keys that COULD be written on some path reaching it, i.e. the union of
        # writes of every strict ancestor. A read is flagged only when the key is
        # never possibly written upstream, has no default, and is not required at
        # start. This avoids false positives on diamond/merge topologies because we
        # consider keys written on ANY reaching path rather than ALL paths.
        if graph.entry_point not in node_ids:
            return

        ancestors = self._compute_ancestors(graph.entry_point, adjacency, node_ids)

        for node in graph.nodes:
            possibly_written: set[str] = set()
            for ancestor_id in ancestors.get(node.id, set()):
                ancestor = next((n for n in graph.nodes if n.id == ancestor_id), None)
                if ancestor is not None:
                    possibly_written.update(ancestor.writes)

            for key in node.reads:
                state_field = graph.state_schema.get(key)
                if state_field is None:
                    continue
                has_default = state_field.default is not None
                if key in possibly_written or has_default or state_field.required_at_start:
                    continue
                report.issues.append(
                    ValidationIssue(
                        code="READ_BEFORE_WRITE",
                        level="warning",
                        message=f"node '{node.id}' may read state key '{key}' before it is written",
                        node_id=node.id,
                        state_key=key,
                    )
                )

    def _compute_ancestors(
        self,
        entry_point: str,
        adjacency: dict[str, list[str]],
        node_ids: set[str],
    ) -> dict[str, set[str]]:
        ancestors: dict[str, set[str]] = {nid: set() for nid in node_ids}
        changed = True
        while changed:
            changed = False
            for src, targets in adjacency.items():
                if src not in node_ids:
                    continue
                src_set = ancestors.get(src, set())
                for tgt in targets:
                    if tgt not in node_ids:
                        continue
                    new = src_set | {src}
                    if not new.issubset(ancestors[tgt]):
                        ancestors[tgt] |= new
                        changed = True
        return ancestors

    def _check_cycles(
        self,
        graph: GraphSpec,
        node_ids: set[str],
        terminal_ids: set[str],
        report: ValidationReport,
    ) -> None:
        graph_adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
        self_loops: set[str] = set()
        for edge in graph.edges:
            if edge.source in node_ids and edge.target in node_ids and edge.target not in terminal_ids:
                graph_adj[edge.source].append(edge.target)
                if edge.source == edge.target:
                    self_loops.add(edge.source)

        cycles = self._strongly_connected_cycles(graph_adj, self_loops)
        if not cycles:
            return

        for cycle_nodes in cycles:
            named = sorted(cycle_nodes)
            if graph.execution.allow_cycles:
                report.issues.append(
                    ValidationIssue(
                        code="CYCLE_DETECTED",
                        level="warning",
                        message=f"cycle detected among nodes: {named}",
                        details={"nodes": named},
                    )
                )
            else:
                report.issues.append(
                    ValidationIssue(
                        code="CYCLE_DETECTED",
                        level="error",
                        message=f"cycle detected among nodes {named} but execution.allow_cycles is false",
                        details={"nodes": named},
                    )
                )

    def _strongly_connected_cycles(
        self,
        adjacency: dict[str, list[str]],
        self_loops: set[str],
    ) -> list[set[str]]:
        index_counter = [0]
        stack: list[str] = []
        on_stack: set[str] = set()
        indices: dict[str, int] = {}
        lowlink: dict[str, int] = {}
        cycles: list[set[str]] = []

        def strongconnect(node: str) -> None:
            indices[node] = index_counter[0]
            lowlink[node] = index_counter[0]
            index_counter[0] += 1
            stack.append(node)
            on_stack.add(node)
            for nxt in adjacency.get(node, []):
                if nxt not in indices:
                    strongconnect(nxt)
                    lowlink[node] = min(lowlink[node], lowlink[nxt])
                elif nxt in on_stack:
                    lowlink[node] = min(lowlink[node], indices[nxt])
            if lowlink[node] == indices[node]:
                component: set[str] = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.add(member)
                    if member == node:
                        break
                if len(component) > 1 or component & self_loops:
                    cycles.append(component)

        for node in adjacency:
            if node not in indices:
                strongconnect(node)
        return cycles

    def _check_priority_ambiguity(self, graph: GraphSpec, report: ValidationReport) -> None:
        by_source: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        for edge in graph.edges:
            by_source[edge.source][edge.priority] += 1
        for source, priorities in by_source.items():
            duplicated = sorted(p for p, count in priorities.items() if count > 1)
            if duplicated:
                report.issues.append(
                    ValidationIssue(
                        code="PRIORITY_AMBIGUITY",
                        level="error",
                        message=(
                            f"node '{source}' has multiple outgoing edges sharing priority {duplicated}; "
                            "deterministic routing is ambiguous"
                        ),
                        node_id=source,
                        details={"priorities": duplicated},
                    )
                )
