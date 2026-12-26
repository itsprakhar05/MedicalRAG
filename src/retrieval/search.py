from src.retrieval.models import embedder, reranker, vector

RRF_SQL = """
WITH lexical AS (
 SELECT c.parent_id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, websearch_to_tsquery('english', %(query)s)) DESC, c.id) AS rank
 FROM child_chunks c JOIN policies p ON p.id=c.policy_id AND p.user_id=c.user_id
 JOIN parent_clauses pc ON pc.id=c.parent_id AND pc.user_id=c.user_id AND pc.policy_id=c.policy_id
 WHERE c.user_id=%(user_id)s AND c.policy_id=%(policy_id)s AND c.is_active AND p.is_active AND pc.is_active AND c.tsv @@ websearch_to_tsquery('english', %(query)s)
 ORDER BY rank LIMIT 100
), semantic AS (
 SELECT c.parent_id, row_number() OVER (ORDER BY c.embedding <=> %(embedding)s::halfvec, c.id) AS rank
 FROM child_chunks c JOIN policies p ON p.id=c.policy_id AND p.user_id=c.user_id
 JOIN parent_clauses pc ON pc.id=c.parent_id AND pc.user_id=c.user_id AND pc.policy_id=c.policy_id
 WHERE c.user_id=%(user_id)s AND c.policy_id=%(policy_id)s AND c.is_active AND p.is_active AND pc.is_active
 ORDER BY c.embedding <=> %(embedding)s::halfvec LIMIT 100
), fused AS (
 SELECT parent_id, sum(score) AS score FROM (
 SELECT parent_id, 1.0/(60+min(rank)) AS score FROM lexical GROUP BY parent_id
 UNION ALL
 SELECT parent_id, 1.0/(60+min(rank)) AS score FROM semantic GROUP BY parent_id
 ) ranks GROUP BY parent_id
)
SELECT pc.id,pc.content,pc.breadcrumb,pc.metadata,f.score FROM fused f
JOIN parent_clauses pc ON pc.id=f.parent_id
JOIN policies p ON p.id=pc.policy_id AND p.user_id=pc.user_id
WHERE pc.user_id=%(user_id)s AND pc.policy_id=%(policy_id)s AND pc.is_active AND p.is_active
ORDER BY f.score DESC, pc.id LIMIT 25
"""

def search(conn, user_id, policy_id, query):
    embedding = embedder().encode('Represent this sentence for searching relevant passages: ' + query, normalize_embeddings=True)
    conn.execute('SET LOCAL hnsw.iterative_scan = relaxed_order')
    return conn.execute(RRF_SQL, {'user_id': user_id, 'policy_id': policy_id, 'query': query, 'embedding': vector(embedding)}).fetchall()

def rerank(query, clauses, limit=6, min_score=0.25):
    if not clauses: return []
    import math
    scores = reranker().predict([(query, c['breadcrumb'] + '\n' + c['content']) for c in clauses])
    ranked = []
    for c, raw in zip(clauses, scores):
        score = 1 / (1 + math.exp(-max(-100.0, min(100.0, float(raw)))))
        if score >= min_score: ranked.append({**c, 'rerank_score': score})
    return sorted(ranked, key=lambda x: x['rerank_score'], reverse=True)[:limit]
