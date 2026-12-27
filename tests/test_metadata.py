import pytest
from pydantic import ValidationError

from src.api.main import Question
from src.ingestion.metadata_tagger import tag_clause
from src.retrieval.filters import metadata_filter
from src.retrieval.search import RRF_SQL


def test_configured_tags_match_whole_phrases():
    assert tag_clause('Exclusions', 'A pre-existing disease has a waiting period.') == {
        'tags': ['exclusions', 'waiting_periods'],
    }
    assert tag_clause('Overview', 'Discover more.') == {'tags': []}


def test_metadata_filter_uses_all_requested_tags_in_both_branches():
    question = Question(policy_id=1, question='What is excluded?', clause_tags=['limits', 'exclusions', 'limits'])
    assert metadata_filter(question.clause_tags).obj == {'tags': ['exclusions', 'limits']}
    assert metadata_filter([]) is None
    assert RRF_SQL.count('pc.metadata @> %(metadata)s::jsonb') == 2
    with pytest.raises(ValidationError, match='Unknown clause tags'):
        Question(policy_id=1, question='What is excluded?', clause_tags=['invalid'])
