from contextlib import contextmanager
from fastapi.testclient import TestClient
from src.api.main import app
from src.auth.security import issue_token
import src.auth.security as security
import src.api.main as api

class Result:
    def __init__(self, value): self.value = value
    def fetchone(self): return self.value
    def fetchall(self): return self.value

class FakeConn:
    def __init__(self): self.search_attempted = False
    def execute(self, sql, params=()):
        if 'FROM users WHERE id=' in sql:
            uid = params[0]
            return Result({'id': uid, 'username': f'user{uid}'})
        if 'WHERE policy_number=' in sql:
            assert 'user_id=%s AND is_active=TRUE' in sql
            return Result([{'id': 101}] if params == ('POL-001', 1) else [])
        if 'id=ANY' in sql:
            return Result([{'id': 101}] if params == (1, [101]) else [])
        if 'INSERT INTO audit_logs' in sql:
            return Result(None)
        if 'SELECT id FROM policies' in sql:
            policy_id, uid = params
            return Result({'id': 101} if (policy_id, uid) == (101, 1) else None)
        raise AssertionError('Unexpected SQL: ' + sql)
    @contextmanager
    def transaction(self): yield

class FakePool:
    def __init__(self): self.conn = FakeConn()
    @contextmanager
    def connection(self): yield self.conn

def test_user_b_cannot_query_user_a_policy(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY', 'test-secret-that-is-at-least-32-characters-long')
    pool = FakePool()
    monkeypatch.setattr(security, 'get_pool', lambda: pool)
    monkeypatch.setattr(api, 'get_pool', lambda: pool)
    def forbidden(*args, **kwargs): raise AssertionError('Search must not run for another user')
    monkeypatch.setattr(api, 'search', forbidden)
    monkeypatch.setattr(api, 'generate', forbidden)
    with TestClient(app) as client:
        response = client.post('/query', json={
            'policy_id': 101, 'question': 'What is covered?', 'clause_tags': ['coverage'],
        }, headers={'Authorization':'Bearer '+issue_token(2)})
        assert response.status_code == 404
        assert client.post('/query', json={
            'policy_number': 'POL-001', 'question': 'What is covered?',
        }, headers={'Authorization': 'Bearer ' + issue_token(2)}).status_code == 404
        assert client.post('/query', json={'policy_id':101,'question':'What is covered?'}).status_code == 401
        assert client.post('/ingest', data={'policy_key':'x'}).status_code == 401


def test_query_accepts_printed_number_or_no_selector(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY', 'test-secret-that-is-at-least-32-characters-long')
    pool = FakePool()
    monkeypatch.setattr(security, 'get_pool', lambda: pool)
    monkeypatch.setattr(api, 'get_pool', lambda: pool)
    scopes = []

    def search(conn, user_id, policy_id, question, tags):
        scopes.append((user_id, policy_id))
        return [{'id': 4, 'policy_id': 101}]

    monkeypatch.setattr(api, 'search', search)
    monkeypatch.setattr(api, 'rerank', lambda question, clauses: clauses)
    monkeypatch.setattr(api, 'generate', lambda question, clauses: {'abstained': True})
    with TestClient(app) as client:
        headers = {'Authorization': 'Bearer ' + issue_token(1)}
        assert client.post('/query', json={'question': 'What is covered?'}, headers=headers).status_code == 200
        assert client.post('/query', json={
            'question': 'What is covered?', 'policy_number': 'pol-001',
        }, headers=headers).status_code == 200
    assert scopes == [(1, None), (1, 101)]
