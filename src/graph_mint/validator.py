from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Literal

from .issues import Issue
from .types import EdgeSpec, GraphSpec, NodeSpec


class ValidationIssue(Issue):
    stage: Literal["validation"] = "validation"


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
        nodes_by_id = {n.id: n for n in graph.nodes}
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

        duplicate_node_ids = sorted(
            node_id for node_id, count in Counter(n.id for n in graph.nodes).items() if count > 1
        )
        if duplicate_node_ids:
            report.issues.append(
                ValidationIssue(
                    code="DUPLICATE_NODE_IDS",
                    level="error",
                    message="node ids must be unique",
                    details=self._id_set_witness("node_ids", duplicate_node_ids),
                )
            )

        edge_ids = [e.id for e in graph.edges]
        duplicate_edge_ids = sorted(edge_id for edge_id, count in Counter(edge_ids).items() if count > 1)
        if duplicate_edge_ids:
            report.issues.append(
                ValidationIssue(
                    code="DUPLICATE_EDGE_IDS",
                    level="error",
                    message="edge ids must be unique",
                    details=self._id_set_witness("edge_ids", duplicate_edge_ids),
                )
            )

        resolved_kind_by_node = {
            node.id: self._resolve_node_kind(node, graph.entry_point) for node in graph.nodes
        }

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
            if node.normalized_kind is None:
                report.issues.append(
                    ValidationIssue(
                        code="MISSING_NORMALIZED_KIND",
                        level="warning",
                        message=(
                            f"node '{node.id}' is missing normalized_kind; inferred as "
                            f"'{resolved_kind_by_node[node.id]}' from legacy fields"
                        ),
                        node_id=node.id,
                    )
                )

        adjacency: dict[str, list[str]] = defaultdict(list)
        outgoing_edges: dict[str, list[EdgeSpec]] = defaultdict(list)
        reverse_adjacency: dict[str, list[str]] = defaultdict(list)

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
                continue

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
                continue

            adjacency[edge.source].append(edge.target)
            outgoing_edges[edge.source].append(edge)
            reverse_adjacency[edge.target].append(edge.source)
            self._check_edge_kind_consistency(edge, report)

        reachable: set[str] = set()
        parents: dict[str, str | None] = {}
        parent_edge_ids: dict[str, str | None] = {}

        if graph.entry_point in node_ids:
            reachable, parents, parent_edge_ids = self._reachable_from_entry(
                graph.entry_point,
                outgoing_edges,
            )

        self._check_entry_exit_semantics(
            graph,
            nodes_by_id,
            terminal_ids,
            resolved_kind_by_node,
            report,
        )
        self._check_terminal_shape(
            graph,
            nodes_by_id,
            outgoing_edges,
            parents,
            parent_edge_ids,
            report,
        )

        if graph.entry_point in node_ids:
            unreachable = sorted(node_ids - reachable)
            if unreachable:
                report.issues.append(
                    ValidationIssue(
                        code="UNREACHABLE_NODES",
                        level="warning",
                        message=f"unreachable nodes detected: {unreachable}",
                        details={
                            **self._id_set_witness("unreachable_nodes", unreachable),
                            "entry_node": graph.entry_point,
                        },
                    )
                )
            if not any(t in reachable for t in terminal_ids):
                fallback_target = self._pick_longest_reachable_target(reachable, parents)
                terminal_witness = self._build_witness(
                    entry_node=graph.entry_point,
                    target_node=fallback_target,
                    parents=parents,
                    parent_edge_ids=parent_edge_ids,
                    extra={"target_node": fallback_target, "terminal_nodes": sorted(terminal_ids)},
                )
                report.issues.append(
                    ValidationIssue(
                        code="TERMINAL_UNREACHABLE",
                        level="error",
                        message="no terminal node is reachable from entry_point",
                        details=terminal_witness,
                    )
                )

            self._check_dead_ends(
                graph,
                reachable,
                outgoing_edges,
                terminal_ids,
                resolved_kind_by_node,
                parents,
                parent_edge_ids,
                report,
            )
            self._check_reverse_reachability(
                graph,
                reachable,
                reverse_adjacency,
                terminal_ids,
                parents,
                parent_edge_ids,
                report,
            )
            self._check_router_shape(
                graph,
                outgoing_edges,
                resolved_kind_by_node,
                parents,
                parent_edge_ids,
                report,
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
        self._check_priority_ambiguity(graph, parents, parent_edge_ids, report)

        return report

    def _resolve_node_kind(self, node: NodeSpec, entry_point: str) -> str:
        if node.normalized_kind is not None:
            return node.normalized_kind
        if node.id == entry_point:
            return "entry"

        legacy = node.kind.strip().lower()
        if legacy in {"router", "decision"}:
            return "router"
        if legacy in {"human", "human_gate", "approval"}:
            return "human_gate"
        if legacy in {"subgraph", "workflow"}:
            return "subgraph"
        if legacy in {"exit", "terminal"}:
            return "exit"
        return "step"

    def _check_edge_kind_consistency(self, edge: EdgeSpec, report: ValidationReport) -> None:
        if edge.kind is None:
            return

        condition = edge.condition.strip()
        is_always = condition == "always"

        if edge.kind in {"unconditional", "fallback"} and not is_always:
            report.issues.append(
                ValidationIssue(
                    code="EDGE_KIND_CONDITION_MISMATCH",
                    level="error",
                    message=(
                        f"edge '{edge.id}' has kind '{edge.kind}' but non-always condition "
                        f"'{edge.condition}'"
                    ),
                    edge_id=edge.id,
                )
            )
        if edge.kind == "conditional" and is_always:
            report.issues.append(
                ValidationIssue(
                    code="EDGE_KIND_CONDITION_MISMATCH",
                    level="warning",
                    message=(
                        f"edge '{edge.id}' is marked conditional but condition is 'always'"
                    ),
                    edge_id=edge.id,
                )
            )

    def _check_entry_exit_semantics(
        self,
        graph: GraphSpec,
        nodes_by_id: dict[str, NodeSpec],
        terminal_ids: set[str],
        resolved_kind_by_node: dict[str, str],
        report: ValidationReport,
    ) -> None:
        if graph.entry_point in nodes_by_id:
            entry_kind = resolved_kind_by_node[graph.entry_point]
            if entry_kind != "entry":
                report.issues.append(
                    ValidationIssue(
                        code="ENTRY_KIND_MISMATCH",
                        level="error",
                        message=(
                            f"entry node '{graph.entry_point}' must have normalized kind 'entry', "
                            f"resolved as '{entry_kind}'"
                        ),
                        node_id=graph.entry_point,
                    )
                )

        for node_id, kind in resolved_kind_by_node.items():
            if kind == "entry" and node_id != graph.entry_point:
                report.issues.append(
                    ValidationIssue(
                        code="MULTIPLE_ENTRY_NODES",
                        level="warning",
                        message=(
                            f"node '{node_id}' is marked as entry but entry_point is '{graph.entry_point}'"
                        ),
                        node_id=node_id,
                    )
                )
            if kind == "exit" and node_id not in terminal_ids:
                report.issues.append(
                    ValidationIssue(
                        code="EXIT_NODE_NOT_TERMINAL",
                        level="error",
                        message=(
                            f"node '{node_id}' is marked as exit but is not listed in terminal_nodes"
                        ),
                        node_id=node_id,
                    )
                )

        for terminal in terminal_ids:
            if terminal in nodes_by_id and resolved_kind_by_node[terminal] != "exit":
                report.issues.append(
                    ValidationIssue(
                        code="TERMINAL_KIND_MISMATCH",
                        level="error",
                        message=(
                            f"terminal node '{terminal}' must have normalized kind 'exit'"
                        ),
                        node_id=terminal,
                    )
                )

    def _reachable_from_entry(
        self,
        entry_point: str,
        outgoing_edges: dict[str, list[EdgeSpec]],
    ) -> tuple[set[str], dict[str, str | None], dict[str, str | None]]:
        seen: set[str] = set()
        parents: dict[str, str | None] = {entry_point: None}
        parent_edge_ids: dict[str, str | None] = {entry_point: None}
        q = deque([entry_point])

        while q:
            cur = q.popleft()
            if cur in seen:
                continue
            seen.add(cur)
            for edge in outgoing_edges.get(cur, []):
                nxt = edge.target
                if nxt not in parents:
                    parents[nxt] = cur
                    parent_edge_ids[nxt] = edge.id
                q.append(nxt)

        return seen, parents, parent_edge_ids

    def _build_path(self, target: str, parents: dict[str, str | None]) -> list[str]:
        if target not in parents:
            return []
        path: list[str] = []
        cur: str | None = target
        while cur is not None:
            path.append(cur)
            cur = parents.get(cur)
        path.reverse()
        return path

    def _build_witness(
        self,
        *,
        entry_node: str,
        target_node: str,
        parents: dict[str, str | None],
        parent_edge_ids: dict[str, str | None],
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        path_nodes = self._build_path(target_node, parents)
        path_edges: list[str] = []
        for node_id in path_nodes[1:]:
            edge_id = parent_edge_ids.get(node_id)
            if edge_id is not None:
                path_edges.append(edge_id)

        details: dict[str, Any] = {
            "witness_type": "path",
            "entry_node": entry_node,
            "path_nodes": path_nodes,
            "path_edges": path_edges,
        }
        if extra:
            details.update(extra)
        return details

    def _id_set_witness(self, field: str, values: list[str]) -> dict[str, Any]:
        return {
            "witness_type": "id_set",
            field: values,
        }

    def _edge_set_witness(self, edge_ids: list[str], *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        details: dict[str, Any] = {
            "witness_type": "edge_set",
            "edge_ids": edge_ids,
        }
        if extra:
            details.update(extra)
        return details

    def _pick_longest_reachable_target(
        self,
        reachable: set[str],
        parents: dict[str, str | None],
    ) -> str:
        if not reachable:
            return ""
        return max(sorted(reachable), key=lambda node_id: len(self._build_path(node_id, parents)))

    def _check_dead_ends(
        self,
        graph: GraphSpec,
        reachable: set[str],
        outgoing_edges: dict[str, list[EdgeSpec]],
        terminal_ids: set[str],
        resolved_kind_by_node: dict[str, str],
        parents: dict[str, str | None],
        parent_edge_ids: dict[str, str | None],
        report: ValidationReport,
    ) -> None:
        for node_id in sorted(reachable):
            if node_id in terminal_ids:
                continue
            kind = resolved_kind_by_node.get(node_id, "step")
            if kind == "exit":
                continue
            if outgoing_edges.get(node_id):
                continue
            witness = self._build_witness(
                entry_node=graph.entry_point,
                target_node=node_id,
                parents=parents,
                parent_edge_ids=parent_edge_ids,
                extra={"stuck_node": node_id},
            )
            report.issues.append(
                ValidationIssue(
                    code="DEAD_END",
                    level="error",
                    message=f"node '{node_id}' is reachable but has no outgoing edges",
                    node_id=node_id,
                    details=witness,
                )
            )

    def _check_reverse_reachability(
        self,
        graph: GraphSpec,
        reachable: set[str],
        reverse_adjacency: dict[str, list[str]],
        terminal_ids: set[str],
        parents: dict[str, str | None],
        parent_edge_ids: dict[str, str | None],
        report: ValidationReport,
    ) -> None:
        can_reach_terminal: set[str] = set()
        q = deque(t for t in terminal_ids if t in reverse_adjacency or t in reachable)

        while q:
            cur = q.popleft()
            if cur in can_reach_terminal:
                continue
            can_reach_terminal.add(cur)
            for prev in reverse_adjacency.get(cur, []):
                q.append(prev)

        for node_id in sorted(reachable):
            if node_id in terminal_ids:
                continue
            if node_id in can_reach_terminal:
                continue
            witness = self._build_witness(
                entry_node=graph.entry_point,
                target_node=node_id,
                parents=parents,
                parent_edge_ids=parent_edge_ids,
                extra={"target_node": node_id},
            )
            report.issues.append(
                ValidationIssue(
                    code="NO_EXIT_PATH",
                    level="error",
                    message=(
                        f"node '{node_id}' is reachable from entry but has no path to any terminal node"
                    ),
                    node_id=node_id,
                    details=witness,
                )
            )

    def _check_router_shape(
        self,
        graph: GraphSpec,
        outgoing_edges: dict[str, list[EdgeSpec]],
        resolved_kind_by_node: dict[str, str],
        parents: dict[str, str | None],
        parent_edge_ids: dict[str, str | None],
        report: ValidationReport,
    ) -> None:
        for node_id, kind in resolved_kind_by_node.items():
            if kind != "router":
                continue
            edges = outgoing_edges.get(node_id, [])
            base_witness = self._build_witness(
                entry_node=graph.entry_point,
                target_node=node_id,
                parents=parents,
                parent_edge_ids=parent_edge_ids,
                extra={"target_node": node_id},
            )

            if not edges:
                report.issues.append(
                    ValidationIssue(
                        code="ROUTER_NO_EDGES",
                        level="error",
                        message=f"router node '{node_id}' must have outgoing edges",
                        node_id=node_id,
                        details=base_witness,
                    )
                )
                continue

            fallback_edges = [edge for edge in edges if edge.kind == "fallback"]
            if len(fallback_edges) > 1:
                report.issues.append(
                    ValidationIssue(
                        code="ROUTER_MULTIPLE_FALLBACKS",
                        level="error",
                        message=(
                            f"router node '{node_id}' has multiple fallback edges: "
                            f"{[edge.id for edge in fallback_edges]}"
                        ),
                        node_id=node_id,
                        details=self._edge_set_witness(
                            [edge.id for edge in fallback_edges],
                            extra={**base_witness, "node_id": node_id},
                        ),
                    )
                )

            if fallback_edges:
                max_priority = max(edge.priority for edge in edges)
                for edge in fallback_edges:
                    if edge.priority != max_priority:
                        report.issues.append(
                            ValidationIssue(
                                code="ROUTER_FALLBACK_PRIORITY",
                                level="warning",
                                message=(
                                    f"router fallback edge '{edge.id}' on node '{node_id}' should have "
                                    "the lowest precedence (highest numeric priority)"
                                ),
                                node_id=node_id,
                                edge_id=edge.id,
                                details=self._edge_set_witness(
                                    [edge.id],
                                    extra={**base_witness, "node_id": node_id},
                                ),
                            )
                        )

            for edge in edges:
                is_always = edge.condition.strip() == "always"
                if edge.kind == "unconditional":
                    report.issues.append(
                        ValidationIssue(
                            code="ROUTER_EDGE_NOT_CONDITIONAL",
                            level="error",
                            message=(
                                f"router node '{node_id}' has unconditional edge '{edge.id}'; "
                                "router edges must be conditional or fallback"
                            ),
                            node_id=node_id,
                            edge_id=edge.id,
                            details=self._edge_set_witness(
                                [edge.id],
                                extra={**base_witness, "node_id": node_id},
                            ),
                        )
                    )
                if edge.kind == "fallback":
                    continue
                if is_always:
                    report.issues.append(
                        ValidationIssue(
                            code="ROUTER_EDGE_NOT_CONDITIONAL",
                            level="error",
                            message=(
                                f"router node '{node_id}' has always-true edge '{edge.id}'; "
                                "router edges must be conditional or explicitly fallback"
                            ),
                            node_id=node_id,
                            edge_id=edge.id,
                            details=self._edge_set_witness(
                                [edge.id],
                                extra={**base_witness, "node_id": node_id},
                            ),
                        )
                    )

    def _check_terminal_shape(
        self,
        graph: GraphSpec,
        nodes_by_id: dict[str, NodeSpec],
        outgoing_edges: dict[str, list[EdgeSpec]],
        parents: dict[str, str | None],
        parent_edge_ids: dict[str, str | None],
        report: ValidationReport,
    ) -> None:
        if not graph.terminal_nodes:
            report.issues.append(
                ValidationIssue(
                    code="TERMINAL_NODES_EMPTY",
                    level="error",
                    message="terminal_nodes must contain at least one terminal id",
                )
            )
            return

        duplicates = sorted(
            terminal
            for terminal, count in Counter(graph.terminal_nodes).items()
            if count > 1
        )
        if duplicates:
            report.issues.append(
                ValidationIssue(
                    code="DUPLICATE_TERMINAL_IDS",
                    level="error",
                    message=f"terminal_nodes contains duplicates: {duplicates}",
                    details=self._id_set_witness("terminal_nodes", duplicates),
                )
            )

        for terminal in graph.terminal_nodes:
            if terminal not in nodes_by_id:
                continue
            if outgoing_edges.get(terminal):
                terminal_path = self._build_witness(
                    entry_node=graph.entry_point,
                    target_node=terminal,
                    parents=parents,
                    parent_edge_ids=parent_edge_ids,
                    extra={"target_node": terminal},
                )
                report.issues.append(
                    ValidationIssue(
                        code="TERMINAL_HAS_OUTGOING_EDGES",
                        level="error",
                        message=(
                            f"terminal node '{terminal}' has outgoing edges; terminal nodes must halt execution"
                        ),
                        node_id=terminal,
                        details=self._edge_set_witness(
                            [edge.id for edge in outgoing_edges[terminal]],
                            extra=terminal_path,
                        ),
                    )
                )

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
            cycle_details = {
                "witness_type": "node_set",
                "cycle_nodes": named,
                "nodes": named,
            }
            if graph.execution.allow_cycles:
                report.issues.append(
                    ValidationIssue(
                        code="CYCLE_DETECTED",
                        level="warning",
                        message=f"cycle detected among nodes: {named}",
                        details=cycle_details,
                    )
                )
            else:
                report.issues.append(
                    ValidationIssue(
                        code="CYCLE_DETECTED",
                        level="error",
                        message=f"cycle detected among nodes {named} but execution.allow_cycles is false",
                        details=cycle_details,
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

    def _check_priority_ambiguity(
        self,
        graph: GraphSpec,
        parents: dict[str, str | None],
        parent_edge_ids: dict[str, str | None],
        report: ValidationReport,
    ) -> None:
        by_source: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        edges_by_source: dict[str, list[EdgeSpec]] = defaultdict(list)
        for edge in graph.edges:
            by_source[edge.source][edge.priority] += 1
            edges_by_source[edge.source].append(edge)
        for source, priorities in by_source.items():
            duplicated = sorted(p for p, count in priorities.items() if count > 1)
            if duplicated:
                conflicting_edges = [
                    edge.id
                    for edge in edges_by_source[source]
                    if edge.priority in set(duplicated)
                ]
                source_witness = self._build_witness(
                    entry_node=graph.entry_point,
                    target_node=source,
                    parents=parents,
                    parent_edge_ids=parent_edge_ids,
                    extra={"target_node": source},
                )
                report.issues.append(
                    ValidationIssue(
                        code="PRIORITY_AMBIGUITY",
                        level="error",
                        message=(
                            f"node '{source}' has multiple outgoing edges sharing priority {duplicated}; "
                            "deterministic routing is ambiguous"
                        ),
                        node_id=source,
                        details=self._edge_set_witness(
                            conflicting_edges,
                            extra={**source_witness, "priorities": duplicated},
                        ),
                    )
                )
