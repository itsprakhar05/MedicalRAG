import json
from unittest.mock import MagicMock

import pytest

from src.generation import pipeline, prompts


CLAUSES = [{'id': 4, 'breadcrumb': 'Benefits', 'content': 'A and B are covered.',
            'metadata': {'private': 'document metadata'}}]
DRAFT = {'citations': [{'id': '4', 'quote': 'A and B are covered.'}],
         'answer': 'Both are covered.'}


@pytest.fixture
def provider(monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(pipeline, 'Groq', lambda **kwargs: client)
    return client.__enter__.return_value.chat.completions.create


def reply(data):
    response = MagicMock()
    response.choices[0].message.content = json.dumps(data)
    return response


@pytest.mark.parametrize('route', ['coverage', 'comparison'])
def test_specialist_and_independent_review(provider, route):
    provider.side_effect = [reply({'route': route}), reply(DRAFT), reply({'approved': True})]
    result = pipeline.generate('What about A and B?', CLAUSES)
    assert result == {**DRAFT, 'abstained': False}
    router, specialist, review = [call.kwargs['messages'] for call in provider.call_args_list]
    assert 'clauses' not in json.loads(router[1]['content'])
    assert prompts.SPECIALISTS[route] in specialist[0]['content']
    assert 'metadata' not in specialist[1]['content']
    assert json.loads(review[1]['content'])['draft'] == result


@pytest.mark.parametrize('replies', [
    [{'route': 'unsupported'}],
    [{'route': ['coverage']}],
    [{'route': 'coverage'}, {'answer': 'Yes', 'citations': [{'id': '9', 'quote': 'A'}]}],
    [{'route': 'coverage'}, DRAFT, {'approved': False}],
    [{'route': 'comparison'}, DRAFT, {'approved': 'true'}],
])
def test_agents_fail_closed(provider, replies):
    provider.side_effect = [reply(data) for data in replies]
    assert pipeline.generate('Question', CLAUSES)['abstained']
    assert provider.call_count == len(replies)


def test_empty_retrieval_skips_agents(provider):
    assert pipeline.generate('Question', [])['abstained']
    provider.assert_not_called()
