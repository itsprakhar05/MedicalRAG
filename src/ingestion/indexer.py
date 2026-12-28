import logging

from psycopg.types.json import Jsonb

from src.db.connection import get_pool
from src.ingestion.metadata_tagger import tag_clause
from src.retrieval.models import EMBEDDING_MODEL, encode_chunks, vector

log = logging.getLogger("uvicorn.error")


def prepare_vectors(user_id, policy_key, children):
    # Previous releases used the same fixed BGE model before recording its name.
    with get_pool().connection() as conn:
        rows = conn.execute("""
            SELECT c.content, c.embedding::text AS embedding
            FROM policies p JOIN child_chunks c
              ON c.policy_id=p.id AND c.user_id=p.user_id
            WHERE p.user_id=%s AND p.policy_key=%s AND p.is_active AND c.is_active
              AND (p.embedding_model IS NULL OR p.embedding_model=%s)
        """, (user_id, policy_key, EMBEDDING_MODEL))
        vectors = {row['content']: row['embedding'] for row in rows}
    missing = list(dict.fromkeys(text for text in children if text not in vectors))
    log.info("ingest chunks=%d new_unique=%d", len(children), len(missing))
    if missing:
        for text, values in zip(missing, encode_chunks(missing), strict=True):
            vectors[text] = vector(values)
    return vectors


def write_version(conn, user_id, key, version, metadata, clauses, vectors, policy_number=None):
    policy_id = conn.execute("""
        INSERT INTO policies(user_id,policy_key,version,pdf_metadata,embedding_model,policy_number)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING id
    """, (user_id, key, version, Jsonb(metadata), EMBEDDING_MODEL, policy_number)).fetchone()['id']
    with conn.cursor() as cur:
        cur.executemany("""
            INSERT INTO parent_clauses(user_id,policy_id,breadcrumb,content,metadata)
            VALUES (%s,%s,%s,%s,%s) RETURNING id
        """, [
            (user_id, policy_id, c.breadcrumb, c.text, Jsonb(tag_clause(c.breadcrumb, c.text)))
            for c in clauses
        ], returning=True)
        ids = [cur.fetchone()['id']]
        while cur.nextset():
            ids.append(cur.fetchone()['id'])
        with cur.copy("""
            COPY child_chunks(user_id,policy_id,parent_id,content,embedding) FROM STDIN
        """) as stream:
            for parent_id, clause in zip(ids, clauses, strict=True):
                for child in clause.children:
                    stream.write_row((user_id, policy_id, parent_id, child, vectors[child]))
    return policy_id
