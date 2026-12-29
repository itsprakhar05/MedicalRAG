from src.ingestion.chunker import chunk_markdown
from src.generation.verifier import verify
from src.retrieval.search import RRF_SQL, rerank


class WordTokenizer:
    def encode(self, text, add_special_tokens=False): return text.split()
    def decode(self, tokens, skip_special_tokens=True): return ' '.join(tokens)
    def num_special_tokens_to_add(self, pair=True): return 4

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
        tokenizer = WordTokenizer()
        max_length = 512
        def predict(self, pairs): return [-2.0, 2.0, 0.0]
    monkeypatch.setattr(module, 'reranker', lambda: MockModel())
    clauses = [{'id': i, 'breadcrumb':'A', 'content':str(i)} for i in range(3)]
    assert [x['id'] for x in rerank('question', clauses)] == [1, 2]

def test_verifier_rejects_unknown_and_fabricated_quotes():
    clauses = [{'id': 1, 'content': 'Covered after waiting period.'}]
    assert not verify({'answer':'Covered', 'citations':[{'id':'1','quote':'Covered'}]}, clauses)['abstained']
    assert verify({'answer':'Covered', 'citations':[{'id':'2','quote':'Covered'}]}, clauses)['abstained']
    assert verify({'answer':'Covered', 'citations':[{'id':'1','quote':'Always covered'}]}, clauses)['abstained']


def test_late_definition_survives_window_reranking(monkeypatch):
    import src.retrieval.search as module

    class MockModel:
        tokenizer = WordTokenizer()
        max_length = 512

        def predict(self, pairs):
            assert all(len(q.split()) + len(p.split()) + 4 <= 512 for q, p in pairs)
            return [4.0 if 'Day Care Expenses means' in p else -5.0 for q, p in pairs]

    monkeypatch.setattr(module, 'reranker', lambda: MockModel())
    content = 'Unrelated text. ' * 600 + 'Day Care Expenses means preauthorized treatment expenses.'
    clauses = [{'id': 1, 'breadcrumb': 'Definitions', 'content': content},
               {'id': 2, 'breadcrumb': 'Other', 'content': 'Unrelated provision.'}]
    result = rerank('What are Day Care Expenses?', clauses)
    assert [row['id'] for row in result] == [1]
    assert result[0]['content'] == content


def test_windows_cover_all_query_and_parent_tokens():
    from src.retrieval.search import rerank_pairs
    class Model:
        tokenizer = WordTokenizer()
        max_length = 512
    query = ' '.join(f'q{i}' for i in range(300))
    content = ' '.join(f'p{i}' for i in range(1400))
    pairs, owners = rerank_pairs(Model(), query, [
        {'breadcrumb': 'Definitions', 'content': content}])
    assert set(query.split()) <= {token for q, p in pairs for token in q.split()}
    assert set(content.split()) <= {token for q, p in pairs for token in p.split()}
    assert set(owners) == {0}
    assert all(len(q.split()) + len(p.split()) + 4 <= 512 for q, p in pairs)


def test_verifier_accepts_typographic_quotes_but_preserves_conditions():
    clauses = [{'id': 140, 'content': '\u201cDay Care Expenses\u201d means expenses preauthorized by the Administrator.'}]
    draft = {'answer': 'These expenses require preauthorization.', 'citations': [
        {'id': '140', 'quote': '"Day Care Expenses" means expenses preauthorized by the Administrator.'}]}
    assert not verify(draft, clauses)['abstained']
    draft['citations'][0]['quote'] = '"Day Care Expenses" means expenses not preauthorized by the Administrator.'
    assert verify(draft, clauses)['abstained']


def test_verifier_tolerates_layout_whitespace_but_not_changed_words():
    clauses = [{'id': 1, 'content': 'Expenses incurred towards medical treatment\nfor a Day Care Treatment /Procedure preauthorized by the Administrator'}]
    quote = 'medical treatment for a Day Care Treatment /Procedure preauthorized by the Administrator'
    draft = {'answer': 'Preauthorization is required.', 'citations': [{'id': '1', 'quote': quote}]}
    assert not verify(draft, clauses)['abstained']
    draft['citations'][0]['quote'] = quote.replace('preauthorized', 'not preauthorized')
    assert verify(draft, clauses)['abstained']
