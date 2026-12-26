import json
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb
from src.auth.security import pwd, issue_token, current_user
from src.db.connection import get_pool
from src.ingestion.parser import parse_pdf
from src.ingestion.chunker import chunk_markdown
from src.retrieval.models import embedder, vector
from src.retrieval.search import search, rerank
from src.generation.pipeline import generate

app = FastAPI(title='Medical Insurance RAG')

class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=72)

class Question(BaseModel):
    policy_id: int
    question: str = Field(min_length=1, max_length=4000)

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
        markdown, metadata = parse_pdf(data)
        clauses = chunk_markdown(markdown)
        if not clauses: raise ValueError('No extractable text found')
        children = [x for clause in clauses for x in clause.children]
        embeddings = embedder().encode(children, normalize_embeddings=True, batch_size=16)
    except Exception as exc:
        raise HTTPException(422, 'PDF extraction or embedding failed') from exc
    with get_pool().connection() as conn:
        with conn.transaction():
            # Serialize versions even when no previous policy exists.
            conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))', (str(user['id']) + ':' + policy_key,))
            version = conn.execute('SELECT COALESCE(MAX(version),0)+1 AS version FROM policies WHERE user_id=%s AND policy_key=%s', (user['id'],policy_key)).fetchone()['version']
            conn.execute('UPDATE child_chunks SET is_active=FALSE WHERE user_id=%s AND policy_id IN (SELECT id FROM policies WHERE user_id=%s AND policy_key=%s AND is_active)', (user['id'],user['id'],policy_key))
            conn.execute('UPDATE parent_clauses SET is_active=FALSE WHERE user_id=%s AND policy_id IN (SELECT id FROM policies WHERE user_id=%s AND policy_key=%s AND is_active)', (user['id'],user['id'],policy_key))
            conn.execute('UPDATE policies SET is_active=FALSE WHERE user_id=%s AND policy_key=%s AND is_active', (user['id'],policy_key))
            policy = conn.execute('INSERT INTO policies(user_id,policy_key,version) VALUES (%s,%s,%s) RETURNING id', (user['id'],policy_key,version)).fetchone()
            index=0
            for clause in clauses:
                parent = conn.execute('INSERT INTO parent_clauses(user_id,policy_id,breadcrumb,content,metadata) VALUES (%s,%s,%s,%s,%s) RETURNING id', (user['id'],policy['id'],clause.breadcrumb,clause.text,Jsonb(metadata))).fetchone()
                for child in clause.children:
                    conn.execute('INSERT INTO child_chunks(user_id,policy_id,parent_id,content,embedding) VALUES (%s,%s,%s,%s,%s::halfvec)', (user['id'],policy['id'],parent['id'],child,vector(embeddings[index])))
                    index += 1
    return {'policy_id':policy['id'], 'policy_key':policy_key, 'version':version, 'clauses':len(clauses), 'chunks':len(children)}

@app.post('/query')
def query(body: Question, user=Depends(current_user)):
    with get_pool().connection() as conn:
        with conn.transaction():
            policy = conn.execute('SELECT id FROM policies WHERE id=%s AND user_id=%s AND is_active=TRUE', (body.policy_id,user['id'])).fetchone()
            if not policy: raise HTTPException(404, 'Policy not found')
            candidates = search(conn, user['id'], body.policy_id, body.question)

    # Release the connection during reranking and remote agent calls.
    result = generate(body.question, rerank(body.question, candidates))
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
