from functools import lru_cache
import logging
from threading import Lock
from time import perf_counter
import torch
from sentence_transformers import SentenceTransformer, CrossEncoder

EMBEDDING_MODEL = 'BAAI/bge-large-en-v1.5'
log = logging.getLogger('uvicorn.error')
_encoding = Lock()
log.info("PyTorch %s, CUDA available=%s", torch.__version__, torch.cuda.is_available())


def load_cached(factory, name):
    try:
        return factory(name, local_files_only=True, device='cpu')
    except OSError:
        return factory(name, device='cpu')

@lru_cache(maxsize=1)
def embedder():
    model = load_cached(SentenceTransformer, EMBEDDING_MODEL)
    if torch.cuda.is_available():
        try:
            model.half().cuda()
        except torch.cuda.OutOfMemoryError:
            log.warning("Insufficient GPU memory, using CPU embeddings")
            model.cpu().float()
    return model


def encode_chunks(texts):
    with _encoding:
        start = perf_counter()
        model = embedder()
        log.info("embedding device=%s load=%.2fs", model.device, perf_counter()-start)
        for offset in range(0, len(texts), 32):
            batch = texts[offset:offset+32]
            values = model.encode(batch, batch_size=8, normalize_embeddings=True,
                                  show_progress_bar=False)
            log.info("embedded %d/%d in %.2fs", offset+len(batch), len(texts),
                     perf_counter()-start)
            yield from values

@lru_cache(maxsize=1)
def reranker():
    # Reserve GPU memory for ingestion on 4 GB devices.
    return load_cached(CrossEncoder, 'BAAI/bge-reranker-v2-m3')

def vector(values):
    return '[' + ','.join(str(float(x)) for x in values) + ']'
