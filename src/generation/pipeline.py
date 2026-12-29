import logging

from groq import APIError, Groq

from src.config import model_settings
from src.generation import prompts
from src.generation.generator import ask
from src.generation.verifier import ABSTENTION, verify


class GenerationUnavailable(RuntimeError):
    pass


log = logging.getLogger('uvicorn.error')


def abstain(reason):
    log.info("query abstained reason=%s", reason)
    return {**ABSTENTION, 'citations': []}


def generate(question, clauses):
    if not clauses:
        return abstain('no_retrieved_clauses')
    sources = []
    policy_groups = {}
    for row in clauses:
        source = dict(id=str(row['id']), breadcrumb=row['breadcrumb'], text=row['content'])
        if 'policy_id' in row:
            source['policy_group'] = policy_groups.setdefault(row['policy_id'], len(policy_groups) + 1)
            source['policy_number'] = row['policy_number']
        sources.append(source)
    try:
        with Groq(timeout=model_settings().generation.timeout_seconds, max_retries=1) as client:
            route = ask(client, prompts.ROUTER, {'question': question}).get('route')
            if not isinstance(route, str) or route not in prompts.SPECIALISTS:
                return abstain('unsupported_or_invalid_route')

            evidence = {'question': question, 'clauses': sources}
            role = prompts.SPECIALISTS[route] + '\n' + prompts.DRAFT
            draft = verify(ask(client, role, evidence), clauses)
            if draft['abstained']:
                return abstain('missing_or_invalid_citations')

            review = ask(client, prompts.REVIEW, {**evidence, 'route': route, 'draft': draft})
            if review == {'approved': True} and review['approved'] is True:
                return draft
    except APIError as exc:
        raise GenerationUnavailable("Answer service unavailable") from exc
    return abstain('review_rejected_or_invalid')
