from src.retrieval.models import embedder, reranker, vector

from time import perf_counter
from src.retrieval.models import _encoding, log
from src.config import model_settings
from src.retrieval.filters import metadata_filter

RRF_SQL = """
WITH lexical AS (
 SELECT c.parent_id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, websearch_to_tsquery('english', %(query)s)) DESC, c.id) AS rank
 FROM child_chunks c JOIN policies p ON p.id=c.policy_id AND p.user_id=c.user_id
 JOIN parent_clauses pc ON pc.id=c.parent_id AND pc.user_id=c.user_id AND pc.policy_id=c.policy_id
 WHERE c.user_id=%(user_id)s AND (%(policy_id)s::bigint IS NULL OR c.policy_id=%(policy_id)s) AND c.is_active AND p.is_active AND pc.is_active AND c.tsv @@ websearch_to_tsquery('english', %(query)s)
 AND (%(metadata)s::jsonb IS NULL OR pc.metadata @> %(metadata)s::jsonb)
 ORDER BY rank LIMIT 100
), semantic AS (
 SELECT c.parent_id, row_number() OVER (ORDER BY c.embedding <=> %(embedding)s::halfvec, c.id) AS rank
 FROM child_chunks c JOIN policies p ON p.id=c.policy_id AND p.user_id=c.user_id
 JOIN parent_clauses pc ON pc.id=c.parent_id AND pc.user_id=c.user_id AND pc.policy_id=c.policy_id
 WHERE c.user_id=%(user_id)s AND (%(policy_id)s::bigint IS NULL OR c.policy_id=%(policy_id)s) AND c.is_active AND p.is_active AND pc.is_active
 AND (%(metadata)s::jsonb IS NULL OR pc.metadata @> %(metadata)s::jsonb)
 ORDER BY c.embedding <=> %(embedding)s::halfvec LIMIT 100
), fused AS (
 SELECT parent_id, sum(score) AS score FROM (
 SELECT parent_id, 1.0/(60+min(rank)) AS score FROM lexical GROUP BY parent_id
 UNION ALL
 SELECT parent_id, 1.0/(60+min(rank)) AS score FROM semantic GROUP BY parent_id
 ) ranks GROUP BY parent_id
)
SELECT pc.id,pc.policy_id,p.policy_number,pc.content,pc.breadcrumb,f.score FROM fused f
JOIN parent_clauses pc ON pc.id=f.parent_id
JOIN policies p ON p.id=pc.policy_id AND p.user_id=pc.user_id
WHERE pc.user_id=%(user_id)s AND (%(policy_id)s::bigint IS NULL OR pc.policy_id=%(policy_id)s) AND pc.is_active AND p.is_active
ORDER BY f.score DESC, pc.id LIMIT 25
"""

def search(conn, user_id, policy_id, query, clause_tags=()):
    metadata = metadata_filter(clause_tags)
    start = perf_counter()
    with _encoding:
        embedding = embedder().encode('Represent this sentence for searching relevant passages: ' + query, normalize_embeddings=True)
    encoded = perf_counter()
    log.info("query embedding including wait=%.2fs", encoded-start)
    conn.execute('SET LOCAL hnsw.iterative_scan = relaxed_order')
    rows = conn.execute(RRF_SQL, {
        'user_id': user_id, 'policy_id': policy_id, 'query': query,
        'embedding': vector(embedding), 'metadata': metadata,
    }).fetchall()
    log.info("query SQL=%.2fs candidates=%d", perf_counter()-encoded, len(rows))
    return rows

def rerank_pairs(model, query, clauses):
    """Cover all text with bounded, overlapping token windows.

    Return the owning parent index alongside each pair so a match late in a
    parent can select the complete parent for generation.
    """
    tokenizer = model.tokenizer
    maximum = model.max_length or 512
    special = tokenizer.num_special_tokens_to_add(pair=True)
    query_size = min(128, (maximum - special) // 2)
    if query_size < 1:
        raise ValueError('Reranker input limit is too small')
    query_tokens = tokenizer.encode(query, add_special_tokens=False)
    questions = [query_tokens[i:i + query_size]
                 for i in range(0, len(query_tokens), query_size)] or [[]]
    pairs, owners = [], []
    for owner, clause in enumerate(clauses):
        tokens = tokenizer.encode(clause['breadcrumb'] + '\n' + clause['content'],
                                  add_special_tokens=False)
        for question in questions:
            budget = maximum - special - len(question)
            overlap = min(64, budget // 4)
            start = 0
            while True:
                window = tokens[start:start + budget]
                pairs.append((tokenizer.decode(question, skip_special_tokens=True),
                              tokenizer.decode(window, skip_special_tokens=True)))
                owners.append(owner)
                if start + budget >= len(tokens):
                    break
                start += budget - overlap
    return pairs, owners


def rerank(query, clauses, limit=None, min_score=None):
    if not clauses: return []
    settings = model_settings().reranking
    limit = settings.limit if limit is None else limit
    min_score = settings.min_score if min_score is None else min_score
    import math
    start = perf_counter()
    with _encoding:
        model = reranker()
        loaded = perf_counter()
        log.info("query reranker wait/load=%.2fs", loaded-start)
        pairs, owners = rerank_pairs(model, query, clauses)
        window_scores = model.predict(pairs)
        scores = [float('-inf')] * len(clauses)
        for owner, raw in zip(owners, window_scores, strict=True):
            if math.isfinite(float(raw)):
                scores[owner] = max(scores[owner], float(raw))
    log.info("query reranking=%.2fs", perf_counter()-loaded)
    ranked = []
    for c, raw in zip(clauses, scores):
        if not math.isfinite(float(raw)):
            continue
        score = 1 / (1 + math.exp(-max(-100.0, min(100.0, float(raw)))))
        if score >= min_score: ranked.append({**c, 'rerank_score': score})
    selected = sorted(ranked, key=lambda x: x['rerank_score'], reverse=True)[:limit]
    log.info('query rerank candidates=%d windows=%d retained=%d cutoff=%.3f',
             len(clauses), len(pairs), len(selected), min_score)
    return selected
