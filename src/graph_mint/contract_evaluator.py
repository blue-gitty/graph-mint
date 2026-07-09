from __future__ import annotations

from typing import Any

from .contracts import (
    ContractViolation,
    GateRequirement,
    Invariant,
    PathPolicy,
    StateAssertion,
    WorkflowContract,
)
from .simulator import SimulationResult
from .trace_analyzer import TraceFacts


def assertion_holds(assertion: StateAssertion, state: dict[str, Any]) -> bool:
    value = state.get(assertion.key)
    op = assertion.op
    if op == "exists":
        return assertion.key in state
    if op == "not_null":
        return value is not None
    if op == "equals":
        return value == assertion.value
    if op == "not_equals":
        return value != assertion.value
    if op == "in":
        expected = assertion.value
        if not isinstance(expected, (list, tuple, set)):
            return False
        return value in expected
    if op == "is_true":
        return value is True
    if op == "is_false":
        return value is False
    return False


def assertions_hold(assertions: list[StateAssertion], state: dict[str, Any]) -> bool:
    return all(assertion_holds(assertion, state) for assertion in assertions)


class ContractEvaluator:
    """Evaluate workflow laws over a single simulation trace."""

    def evaluate_trace(
        self,
        contract: WorkflowContract,
        facts: TraceFacts,
        *,
        inputs: dict[str, Any] | None = None,
    ) -> list[ContractViolation]:
        if not facts.success:
            return []

        violations: list[ContractViolation] = []
        state = facts.evaluation_state()
        witness_trace = facts.node_ids

        for invariant in contract.invariants:
            violations.extend(
                self._evaluate_invariant(invariant, facts, state, witness_trace, inputs)
            )

        for policy in contract.path_policies:
            violations.extend(
                self._evaluate_path_policy(policy, facts, state, witness_trace, inputs)
            )

        for gate in contract.gate_requirements:
            violations.extend(
                self._evaluate_gate_requirement(gate, facts, state, witness_trace, inputs)
            )

        return violations

    def evaluate_result(
        self,
        contract: WorkflowContract,
        result: SimulationResult,
        *,
        inputs: dict[str, Any] | None = None,
    ) -> list[ContractViolation]:
        return self.evaluate_trace(contract, TraceFacts.from_result(result), inputs=inputs)

    def _evaluate_invariant(
        self,
        invariant: Invariant,
        facts: TraceFacts,
        state: dict[str, Any],
        witness_trace: list[str],
        inputs: dict[str, Any] | None,
    ) -> list[ContractViolation]:
        if invariant.scope != "terminal":
            return []
        if invariant.when and not assertions_hold(invariant.when, state):
            return []

        violations: list[ContractViolation] = []
        for assertion in invariant.assertions:
            if assertion_holds(assertion, state):
                continue
            violations.append(
                ContractViolation(
                    code="INVARIANT_VIOLATION",
                    level="error",
                    message=(
                        f"Invariant '{invariant.id}' failed: "
                        f"expected {assertion.key} {assertion.op}"
                        + (f" {assertion.value!r}" if assertion.value is not None else "")
                        + f", got {state.get(assertion.key)!r}"
                    ),
                    contract_id=invariant.id,
                    trace=witness_trace,
                    state_key=assertion.key,
                    inputs=inputs,
                    suggestion=_invariant_suggestion(invariant.id, assertion.key),
                )
            )
        return violations

    def _evaluate_path_policy(
        self,
        policy: PathPolicy,
        facts: TraceFacts,
        state: dict[str, Any],
        witness_trace: list[str],
        inputs: dict[str, Any] | None,
    ) -> list[ContractViolation]:
        if not _path_policy_applies(policy, facts, state):
            return []

        violations: list[ContractViolation] = []

        for node_id in policy.must_visit:
            if node_id in facts.visited:
                continue
            violations.append(
                ContractViolation(
                    code="POLICY_VIOLATION",
                    level="error",
                    message=(
                        f"Path policy '{policy.id}' requires visiting '{node_id}' "
                        f"but trace did not include it"
                    ),
                    contract_id=policy.id,
                    node_id=node_id,
                    trace=witness_trace,
                    inputs=inputs,
                    suggestion=policy.description,
                )
            )

        if policy.must_visit_one_of:
            if not any(node_id in facts.visited for node_id in policy.must_visit_one_of):
                violations.append(
                    ContractViolation(
                        code="POLICY_VIOLATION",
                        level="error",
                        message=(
                            f"Path policy '{policy.id}' requires visiting one of "
                            f"{policy.must_visit_one_of}, but trace visited none of them"
                        ),
                        contract_id=policy.id,
                        trace=witness_trace,
                        inputs=inputs,
                        suggestion=policy.description,
                    )
                )

        if policy.ordered is not None:
            before = policy.ordered.before
            for after_node in policy.ordered.after_any:
                if after_node not in facts.visited:
                    continue
                if before not in facts.visited or not facts.visited_before(before, after_node):
                    violations.append(
                        ContractViolation(
                            code="POLICY_VIOLATION",
                            level="error",
                            message=(
                                f"Path policy '{policy.id}' requires '{before}' before "
                                f"'{after_node}', but visit order was "
                                f"{' -> '.join(witness_trace)}"
                            ),
                            contract_id=policy.id,
                            node_id=after_node,
                            trace=witness_trace,
                            inputs=inputs,
                            suggestion=policy.description,
                        )
                    )

        for assertion in policy.final_state:
            if assertion_holds(assertion, state):
                continue
            violations.append(
                ContractViolation(
                    code="POLICY_VIOLATION",
                    level="error",
                    message=(
                        f"Path policy '{policy.id}' expected final state "
                        f"{assertion.key} {assertion.op}, got {state.get(assertion.key)!r}"
                    ),
                    contract_id=policy.id,
                    trace=witness_trace,
                    state_key=assertion.key,
                    inputs=inputs,
                    suggestion=policy.description,
                )
            )

        return violations

    def _evaluate_gate_requirement(
        self,
        gate: GateRequirement,
        facts: TraceFacts,
        state: dict[str, Any],
        witness_trace: list[str],
        inputs: dict[str, Any] | None,
    ) -> list[ContractViolation]:
        if gate.applies_when and not assertions_hold(gate.applies_when, state):
            return []

        violations: list[ContractViolation] = []
        for protected in gate.required_before:
            if not _gate_protection_triggered(protected, facts):
                continue
            if protected == facts.ended_at and protected not in facts.visited:
                if gate.gate_node in facts.visited:
                    continue
                violations.append(
                    _gate_violation(
                        gate,
                        protected,
                        witness_trace,
                        inputs,
                        message=(
                            f"Gate '{gate.id}' requires '{gate.gate_node}' before reaching "
                            f"'{protected}', but gate was not visited"
                        ),
                    )
                )
                continue

            if protected not in facts.visited:
                continue
            if gate.gate_node in facts.visited and facts.visited_before(
                gate.gate_node, protected
            ):
                continue
            violations.append(
                _gate_violation(
                    gate,
                    protected,
                    witness_trace,
                    inputs,
                    message=(
                        f"Gate '{gate.id}' requires '{gate.gate_node}' before "
                        f"'{protected}', but visit order was {' -> '.join(witness_trace)}"
                    ),
                )
            )
        return violations


def _path_policy_applies(policy: PathPolicy, facts: TraceFacts, state: dict[str, Any]) -> bool:
    selector = policy.when
    if selector.reaches is not None and selector.reaches not in facts.visited:
        return False
    if selector.ends_at is not None and facts.ended_at != selector.ends_at:
        return False
    if selector.state and not assertions_hold(selector.state, state):
        return False
    if selector.visited and not all(node_id in facts.visited for node_id in selector.visited):
        return False
    if (
        selector.reaches is None
        and selector.ends_at is None
        and not selector.state
        and not selector.visited
    ):
        return False
    return True


def _gate_protection_triggered(protected: str, facts: TraceFacts) -> bool:
    if protected == facts.ended_at:
        return True
    return protected in facts.visited


def _gate_violation(
    gate: GateRequirement,
    protected: str,
    witness_trace: list[str],
    inputs: dict[str, Any] | None,
    *,
    message: str,
) -> ContractViolation:
    return ContractViolation(
        code="GATE_VIOLATION",
        level="error",
        message=message,
        contract_id=gate.id,
        node_id=gate.gate_node,
        trace=witness_trace,
        inputs=inputs,
        suggestion=(
            f"Add or enforce gate node '{gate.gate_node}' before '{protected}'. "
            f"{gate.description}"
        ),
    )


def _invariant_suggestion(invariant_id: str, state_key: str) -> str:
    if invariant_id == "successful_paths_have_final_status":
        return (
            "Add a terminalizing node that writes final_status, or write final_status "
            "on the branch that reaches END"
        )
    if invariant_id == "unknown_ends_needs_clarification":
        return "Ensure unknown issue paths set final_status to needs_clarification"
    if invariant_id == "bug_end_has_bug_label":
        return "Ensure bug paths apply the bug label before ending"
    return f"Fix workflow so {state_key} satisfies invariant '{invariant_id}'"
