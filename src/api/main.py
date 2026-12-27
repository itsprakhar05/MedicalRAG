import json
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field, field_validator
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from src.auth.security import pwd, issue_token, current_user
from src.db.connection import get_pool
from src.ingestion.parser import parse_pdf
from src.ingestion.chunker import chunk_markdown
from time import perf_counter
from src.ingestion.indexer import log, prepare_vectors, write_version
from src.retrieval.search import search, rerank
from src.retrieval.filters import validate_clause_tags
from src.generation.pipeline import generate, GenerationUnavailable

from contextlib import asynccontextmanager
from threading import Thread
import os
from src.retrieval.models import warm_models


@asynccontextmanager
async def lifespan(app):
    if os.getenv('PRELOAD_MODELS') == '1':
        Thread(target=warm_models, name='model-warmup', daemon=True).start()
    yield


app = FastAPI(title='Medical Insurance RAG', lifespan=lifespan)

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=72)

class Question(BaseModel):
    policy_id: int
    question: str = Field(min_length=1, max_length=4000)
    clause_tags: list[str] = Field(default_factory=list, max_length=20)

    @field_validator('clause_tags')
    @classmethod
    def known_tags(cls, tags):
        return validate_clause_tags(tags)

def token(user_id):
    return {'access_token': issue_token(user_id), 'token_type': 'bearer'}

@app.post('/auth/register', status_code=201)
def register(body: Credentials):
    try:
        with get_pool().connection() as conn:
            row = conn.execute('INSERT INTO users(username,password_hash) VALUES (%s,%s) RETURNING id', (body.username, pwd.hash(body.password))).fetchone()
            result = token(row['id'])
        return result
    except UniqueViolation:
        raise HTTPException(409, 'Username already exists')

@app.post('/auth/login')
def login(body: Credentials):
    with get_pool().connection() as conn:
        row = conn.execute('SELECT id,password_hash FROM users WHERE username=%s AND is_active=TRUE', (body.username,)).fetchone()
    if not row or not pwd.verify(body.password, row['password_hash']):
        raise HTTPException(401, 'Invalid credentials', headers={'WWW-Authenticate':'Bearer'})
    return token(row['id'])

@app.post('/ingest')
def ingest(policy_key: str = Form(min_length=1, max_length=200), file: UploadFile = File(), user=Depends(current_user)):
    data = file.file.read(30*1024*1024+1)
    if len(data)>30*1024*1024: raise HTTPException(413, 'PDF exceeds 30 MB')
    if not data.startswith(b'%PDF-'): raise HTTPException(400, 'Expected a PDF file')
    try:
        start = perf_counter()
        markdown, metadata = parse_pdf(data)
        parsed = perf_counter()
        log.info("ingest parse=%.2fs", parsed-start)
        clauses = chunk_markdown(markdown)
        if not clauses: raise ValueError('No extractable text found')
        children = [x for clause in clauses for x in clause.children]
        chunked = perf_counter()
        log.info("ingest chunk=%.2fs", chunked-parsed)
    except Exception as exc:
        raise HTTPException(422, 'PDF extraction failed') from exc
    vectors = prepare_vectors(user['id'], policy_key, children)
    encoded = perf_counter()
    log.info("ingest vector preparation=%.2fs", encoded-chunked)
    with get_pool().connection() as conn:
        with conn.transaction():
            # Serialize versions even when no previous policy exists.
            conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (str(user['id']) + ':' + policy_key,))
            version = conn.execute('SELECT COALESCE(MAX(version),0)+1 AS version FROM policies WHERE user_id=%s AND policy_key=%s', (user['id'],policy_key)).fetchone()['version']
            conn.execute('UPDATE child_chunks SET is_active=FALSE WHERE user_id=%s AND policy_id IN (SELECT id FROM policies WHERE user_id=%s AND policy_key=%s AND is_active)', (user['id'],user['id'],policy_key))
            conn.execute('UPDATE parent_clauses SET is_active=FALSE WHERE user_id=%s AND policy_id IN (SELECT id FROM policies WHERE user_id=%s AND policy_key=%s AND is_active)', (user['id'],user['id'],policy_key))
            conn.execute('UPDATE policies SET is_active=FALSE WHERE user_id=%s AND policy_key=%s AND is_active', (user['id'],policy_key))
            policy_id = write_version(conn, user['id'], policy_key, version, metadata, clauses, vectors)
    end = perf_counter()
    log.info("ingest database=%.2fs total=%.2fs", end-encoded, end-start)
    return {'policy_id': policy_id, 'policy_key': policy_key, 'version': version,
            'clauses': len(clauses), 'chunks': len(children)}

@app.post('/query')
def query(body: Question, user=Depends(current_user)):
    with get_pool().connection() as conn:
        with conn.transaction():
            policy = conn.execute('SELECT id FROM policies WHERE id=%s AND user_id=%s AND is_active=TRUE', (body.policy_id,user['id'])).fetchone()
            if not policy: raise HTTPException(404, 'Policy not found')
            candidates = search(conn, user['id'], body.policy_id, body.question, body.clause_tags)

    # Release the connection during reranking and remote agent calls.
    try:
        result = generate(body.question, rerank(body.question, candidates))
    except GenerationUnavailable:
        raise HTTPException(503, 'Answer service unavailable. Please retry later.')
    with get_pool().connection() as conn:
        with conn.transaction():
            active = conn.execute(
                'SELECT id FROM policies WHERE id=%s AND user_id=%s AND is_active=TRUE FOR SHARE',
                (body.policy_id, user['id']),
            ).fetchone()
            if not active:
                raise HTTPException(404, 'Policy not found')
            conn.execute('INSERT INTO audit_logs(user_id,policy_id,question,response) VALUES (%s,%s,%s,%s)', (user['id'],body.policy_id,body.question,Jsonb(result)))
    return result
