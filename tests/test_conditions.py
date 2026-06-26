import pytest

from graph_mint.conditions import ConditionError, evaluate_condition


def test_always_is_true():
    assert evaluate_condition("always", {}) is True


def test_example_boolean_condition():
    assert evaluate_condition("state.validation_status == true", {"validation_status": True})
    assert not evaluate_condition("state.validation_status == true", {"validation_status": False})


def test_example_null_condition():
    assert evaluate_condition("state.processed_data != null", {"processed_data": "x"})
    assert not evaluate_condition("state.processed_data != null", {"processed_data": None})


def test_boolean_and_or_not():
    state = {"a": True, "b": False}
    assert evaluate_condition("state.a == true and state.b == false", state)
    assert evaluate_condition("state.a == true or state.b == true", state)
    assert evaluate_condition("not state.b == true", state)


def test_numeric_comparisons():
    assert evaluate_condition("state.count >= 3", {"count": 5})
    assert not evaluate_condition("state.count < 1", {"count": 5})


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('echo hi')",
        "len(state)",
        "state.x.y == 1",
        "open('f')",
        "(lambda: 1)()",
        "state['x']",
    ],
)
def test_disallowed_expressions_are_rejected(expr):
    with pytest.raises(ConditionError):
        evaluate_condition(expr, {"x": 1})
