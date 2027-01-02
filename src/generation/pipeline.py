import logging

from groq import APIError, Groq

from src.config import model_settings
from src.generation.graph import build_generation_graph
from src.generation.generator import ask
from src.generation.verifier import ABSTENTION


class GenerationUnavailable(RuntimeError):
    pass


log = logging.getLogger('uvicorn.error')


def abstain(reason):
    log.info("query abstained reason=%s", reason)
    return {**ABSTENTION, 'citations': []}


def generate(question, clauses):
    if not clauses:
        return abstain('no_retrieved_clauses')
    try:
        with Groq(timeout=model_settings().generation.timeout_seconds, max_retries=1) as client:
            graph = build_generation_graph(lambda role, payload: ask(client, role, payload), abstain)
            return graph.invoke({'question': question, 'clauses': clauses})['result']
    except APIError as exc:
        raise GenerationUnavailable("Answer service unavailable") from exc
