from unittest.mock import Mock

from src.generation.graph import build_generation_graph
from src.generation.pipeline import abstain


def test_graph_runs_explicit_validation_and_review_nodes():
    call = Mock(side_effect=[
        {'route': 'coverage'},
        {'answer': 'Approval is required.', 'citations': [{'id': '1', 'quote': 'Approval is required.'}]},
        {'approved': True},
    ])
    graph = build_generation_graph(call, abstain)
    updates = list(graph.stream({
        'question': 'Is approval required?',
        'clauses': [{'id': 1, 'breadcrumb': 'Conditions', 'content': 'Approval is required.'}],
    }, stream_mode='updates'))
    assert [next(iter(update)) for update in updates] == ['prepare', 'route', 'draft', 'validate', 'review']
    assert updates[-1]['review']['result']['abstained'] is False


def test_reused_graph_does_not_leak_prior_result_into_empty_request():
    call = Mock(return_value={'route': 'unsupported'})
    graph = build_generation_graph(call, abstain)
    graph.invoke({'question': 'First', 'clauses': [{'id': 1, 'breadcrumb': 'A', 'content': 'Private text'}]})
    state = graph.invoke({'question': 'Second', 'clauses': []})
    assert state['reason'] == 'no_retrieved_clauses'
    assert state['result']['abstained'] is True
    assert 'sources' not in state
    call.assert_called_once()
