from groq import APIError, Groq

from src.generation import prompts
from src.generation.generator import ask
from src.generation.verifier import ABSTENTION, verify


def generate(question, clauses):
    if not clauses:
        return ABSTENTION.copy()
    sources = [
        dict(id=str(row['id']), breadcrumb=row['breadcrumb'], text=row['content'])
        for row in clauses
    ]
    try:
        with Groq(timeout=30, max_retries=0) as client:
            route = ask(client, prompts.ROUTER, {'question': question}).get('route')
            if not isinstance(route, str) or route not in prompts.SPECIALISTS:
                return ABSTENTION.copy()

            evidence = {'question': question, 'clauses': sources}
            role = prompts.SPECIALISTS[route] + '\n' + prompts.DRAFT
            draft = verify(ask(client, role, evidence), clauses)
            if draft['abstained']:
                return draft

            review = ask(client, prompts.REVIEW, {**evidence, 'route': route, 'draft': draft})
            if review == {'approved': True} and review['approved'] is True:
                return draft
    except APIError:
        # Never return an unreviewed answer when a provider call fails.
        return ABSTENTION.copy()
    return ABSTENTION.copy()
