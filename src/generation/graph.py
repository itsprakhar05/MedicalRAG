"""Request-scoped LangGraph orchestration for evidence-grounded answers."""

from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from src.generation import prompts
from src.generation.verifier import verify


class AnswerState(TypedDict, total=False):
    question: str
    clauses: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    route: str
    raw_draft: dict[str, Any]
    draft: dict[str, Any]
    reason: str
    result: dict[str, Any]


def build_generation_graph(call: Callable, abstain: Callable):
    """Bind a request's model caller; never checkpoint policy data or clients."""
    def prepare(state: AnswerState):
        if not state['clauses']:
            return {'reason': 'no_retrieved_clauses'}
        sources, groups = [], {}
        for row in state['clauses']:
            source = dict(id=str(row['id']), breadcrumb=row['breadcrumb'], text=row['content'])
            if 'policy_id' in row:
                source['policy_group'] = groups.setdefault(row['policy_id'], len(groups) + 1)
                source['policy_number'] = row.get('policy_number')
            sources.append(source)
        return {'sources': sources}

    def route(state: AnswerState):
        selected = call(prompts.ROUTER, {'question': state['question']}).get('route')
        if not isinstance(selected, str) or selected not in prompts.SPECIALISTS:
            return {'reason': 'unsupported_or_invalid_route'}
        return {'route': selected}

    def draft(state: AnswerState):
        role = prompts.SPECIALISTS[state['route']] + '\n' + prompts.DRAFT
        return {'raw_draft': call(role, {'question': state['question'], 'clauses': state['sources']})}

    def validate(state: AnswerState):
        checked = verify(state['raw_draft'], state['clauses'])
        if checked['abstained']:
            return {'reason': 'missing_or_invalid_citations'}
        return {'draft': checked}

    def review(state: AnswerState):
        verdict = call(prompts.REVIEW, {
            'question': state['question'], 'clauses': state['sources'],
            'route': state['route'], 'draft': state['draft'],
        })
        if verdict == {'approved': True} and verdict['approved'] is True:
            return {'result': state['draft']}
        return {'reason': 'review_rejected_or_invalid'}

    def reject(state: AnswerState):
        return {'result': abstain(state['reason'])}

    def continuation(next_node):
        return lambda state: 'abstain' if state.get('reason') else next_node

    builder = StateGraph(AnswerState)
    for name, node in [('prepare', prepare), ('route', route), ('draft', draft),
                       ('validate', validate), ('review', review), ('abstain', reject)]:
        builder.add_node(name, node)
    builder.add_edge(START, 'prepare')
    builder.add_conditional_edges('prepare', continuation('route'), ['route', 'abstain'])
    builder.add_conditional_edges('route', continuation('draft'), ['draft', 'abstain'])
    builder.add_edge('draft', 'validate')
    builder.add_conditional_edges('validate', continuation('review'), ['review', 'abstain'])
    builder.add_conditional_edges('review', continuation(END), [END, 'abstain'])
    builder.add_edge('abstain', END)
    return builder.compile()
