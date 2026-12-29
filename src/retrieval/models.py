from functools import lru_cache
import logging
from threading import Lock
from time import perf_counter
import torch
from sentence_transformers import SentenceTransformer, CrossEncoder
from src.config import model_settings

EMBEDDING_MODEL = model_settings().embedding.name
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
            values = model.encode(batch, batch_size=4, normalize_embeddings=True,
                                  show_progress_bar=False)
            log.info("embedded %d/%d in %.2fs", offset+len(batch), len(texts),
                     perf_counter()-start)
            yield from values

class PolicyReranker(CrossEncoder):
    def predict(self, pairs):
        for size in (2, 1):
            try:
                return super().predict(pairs, batch_size=size, show_progress_bar=False)
            except torch.cuda.OutOfMemoryError:
                log.warning("GPU memory exhausted at rerank batch size %d", size)
            torch.cuda.empty_cache()
        self.cpu().float()
        return super().predict(pairs, batch_size=1, show_progress_bar=False)


@lru_cache(maxsize=1)
def reranker():
    model = load_cached(PolicyReranker, model_settings().reranking.name)

    model.max_length = 512  # search.rerank windows long passages to cover all text
    # search.rerank applies sigmoid to the raw logits.
    model.activation_fn = torch.nn.Identity()
    if torch.cuda.is_available():
        try:
            model.half().cuda()
        except torch.cuda.OutOfMemoryError:
            log.warning("Insufficient GPU memory, using CPU reranking")
            model.cpu().float()
    log.info("reranker device=%s", model.device)
    return model

def warm_models():
    start = perf_counter()
    try:
        with _encoding:
            embedder()
            reranker()
        log.info("Query models ready in %.2fs", perf_counter()-start)
    except Exception:
        log.exception("Model warmup failed, will retry on request")


def vector(values):
    return '[' + ','.join(str(float(x)) for x in values) + ']'
