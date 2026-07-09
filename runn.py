from graph_mint.contract_evaluator import ContractEvaluator
from graph_mint.contracts import load_contracts
from graph_mint.schemas import load_graph
from graph_mint.simulator import GraphSimulator

graph = load_graph("examples/github_issue_triage/graph.yaml")
contract = load_contracts("examples/github_issue_triage/contracts.yaml")
inputs = {"issue_text": "...", "ticket_type": "feature_request", "has_use_case": True}

result = GraphSimulator(graph).simulate(inputs)
for v in ContractEvaluator().evaluate_result(contract, result, inputs=inputs):
    print('           ')
    print(v.contract_id, "->", v.suggestion)
    print('--------------------------------')
    print(v.message)
    print('--------------------------------')
    print(v.trace)
    print('--------------------------------')
    print(v.state_key)
    print('--------------------------------')
    print(v.inputs)
    print('--------------------------------')
    print(v.node_id)
    