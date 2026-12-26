from functools import lru_cache
from sentence_transformers import SentenceTransformer, CrossEncoder

@lru_cache(maxsize=1)
def embedder():
    return SentenceTransformer('BAAI/bge-large-en-v1.5')

@lru_cache(maxsize=1)
def reranker():
    return CrossEncoder('BAAI/bge-reranker-v2-m3')

def vector(values):
    return '[' + ','.join(str(float(x)) for x in values) + ']'
