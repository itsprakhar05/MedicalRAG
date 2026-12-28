import argparse
import math
import os
from pathlib import Path
from time import perf_counter

import httpx
from pydantic import BaseModel, Field, StrictBool, TypeAdapter


class Case(BaseModel, extra='forbid'):
    id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=4000)
    clause_tags: list[str] = Field(default_factory=list)
    abstained: StrictBool
    quote_contains: list[str] = Field(default_factory=list)
    answer_contains: list[str] = Field(default_factory=list)


class Result(BaseModel):
    id: str
    elapsed_ms: float = Field(ge=0, allow_inf_nan=False)
    issues: list[str]


class Report(BaseModel):
    results: list[Result] = Field(min_length=1)

    @property
    def pass_rate(self):
        return sum(not result.issues for result in self.results) / len(self.results)

    @property
    def p95_ms(self):
        times = sorted(result.elapsed_ms for result in self.results)
        return times[math.ceil(len(times) * .95) - 1]


class Citation(BaseModel):
    id: str | int
    quote: str = Field(min_length=1)


class Answer(BaseModel):
    answer: str = Field(min_length=1)
    citations: list[Citation]
    abstained: StrictBool


def score(case, response):
    if response.status_code != 200:
        return [f'HTTP {response.status_code}']
    try:
        answer = Answer.model_validate_json(response.content)
    except ValueError:
        return ['invalid answer response']

    issues = []
    if answer.abstained != case.abstained:
        issues.append('unexpected abstention outcome')
    if bool(answer.citations) == answer.abstained:
        issues.append('citations do not match abstention outcome')
    quotes = [citation.quote.casefold() for citation in answer.citations]
    if any(not any(phrase.casefold() in quote for quote in quotes) for phrase in case.quote_contains):
        issues.append('expected quote text missing')
    if any(phrase.casefold() not in answer.answer.casefold() for phrase in case.answer_contains):
        issues.append('expected answer text missing')
    return issues


def run_cases(client, cases, policy_id=None, *, policy_number=None):
    selector = {}
    if policy_id is not None:
        selector['policy_id'] = policy_id
    if policy_number is not None:
        selector['policy_number'] = policy_number
    results = []
    for case in cases:
        start = perf_counter()
        try:
            response = client.post('/query', json={
                **selector, 'question': case.question, 'clause_tags': case.clause_tags,
            })
        except httpx.RequestError as exc:
            issues = [type(exc).__name__]
        else:
            issues = score(case, response)
        results.append(Result(id=case.id, elapsed_ms=(perf_counter() - start) * 1000, issues=issues))
    return Report(results=results)


def main():
    parser = argparse.ArgumentParser(description='Evaluate an authenticated MedicalRAG API.')
    parser.add_argument('--dataset', type=Path, required=True)
    selector = parser.add_mutually_exclusive_group()
    selector.add_argument('--policy-number')
    selector.add_argument('--policy-id', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    args = parser.parse_args()
    token = os.getenv('RAG_EVAL_TOKEN')
    if not token:
        parser.error('Set RAG_EVAL_TOKEN to the bearer token for the evaluation policy owner.')
    try:
        cases = TypeAdapter(list[Case]).validate_json(args.dataset.read_bytes())
    except (OSError, ValueError) as exc:
        parser.error(f'Invalid dataset: {exc}')
    if not cases or len({case.id for case in cases}) != len(cases):
        parser.error('Dataset must contain at least one case and unique case IDs.')

    with httpx.Client(base_url=args.base_url, headers={'Authorization': f'Bearer {token}'}, timeout=120) as client:
        report = run_cases(client, cases, args.policy_id, policy_number=args.policy_number)
    args.output.write_text(report.model_dump_json(indent=2) + '\n', encoding='utf-8')
    print(f'{report.pass_rate:.1%} passed, p95 {report.p95_ms:.0f} ms')


if __name__ == '__main__':
    main()
