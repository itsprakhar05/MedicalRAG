from src.ingestion.chunker import chunk_markdown
from src.generation.verifier import verify
from src.retrieval.search import RRF_SQL, rerank

def test_table_is_atomic_and_breadcrumb_is_present():
    table = '| benefit | coverage |\n| --- | --- |\n' + '\n'.join(f'| item {i} | covered |' for i in range(150))
    clauses = chunk_markdown('# Policy\n## Benefits\n\n' + table + '\n\nFinal sentence.')
    containing = [c for c in clauses if table in c.text]
    assert len(containing) == 1
    assert all('| benefit | coverage |' in child for child in containing[0].children if '| item' in child)
    assert all(any(f'| item {i} | covered |' in child for child in containing[0].children) for i in range(150))
    assert containing[0].breadcrumb == 'Policy > Benefits'
    assert all(child.startswith('Policy > Benefits') for child in containing[0].children)

def test_rrf_sql_filters_and_deduplicates_parents():
    sql = ' '.join(RRF_SQL.lower().split())
    assert 'websearch_to_tsquery' in sql and '<=>' in sql
    assert 'group by parent_id' in sql and 'limit 25' in sql
    assert sql.count('where c.user_id=%(user_id)s') == 2
    assert sql.count('(%(policy_id)s::bigint is null or c.policy_id=%(policy_id)s)') == 2
    assert sql.count('and c.is_active and p.is_active and pc.is_active') == 2

def test_rerank_orders_and_filters(monkeypatch):
    import src.retrieval.search as module
    class MockModel:
        def predict(self, pairs): return [-2.0, 2.0, 0.0]
    monkeypatch.setattr(module, 'reranker', lambda: MockModel())
    clauses = [{'id': i, 'breadcrumb':'A', 'content':str(i)} for i in range(3)]
    assert [x['id'] for x in rerank('question', clauses)] == [1, 2]

def test_verifier_rejects_unknown_and_fabricated_quotes():
    clauses = [{'id': 1, 'content': 'Covered after waiting period.'}]
    assert not verify({'answer':'Covered', 'citations':[{'id':'1','quote':'Covered'}]}, clauses)['abstained']
    assert verify({'answer':'Covered', 'citations':[{'id':'2','quote':'Covered'}]}, clauses)['abstained']
    assert verify({'answer':'Covered', 'citations':[{'id':'1','quote':'Always covered'}]}, clauses)['abstained']
