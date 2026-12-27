import httpx

from eval.regression_gate import regressions
from eval.run_eval import Case, Report, Result, run_cases


def test_eval_checks_cited_answers_and_http_failures():
    def send(request):
        assert request.url.path == '/query'
        assert request.headers['Authorization'] == 'Bearer test-token'
        return httpx.Response(200, json={
            'answer': 'ICU bed expenses are included.',
            'citations': [{'id': '4', 'quote': 'ICU bed expenses'}],
            'abstained': False,
        }) if b'ICU' in request.content else httpx.Response(503)

    cases = [
        Case(id='icu', question='What is ICU?', abstained=False, quote_contains=['icu bed']),
        Case(id='other', question='What else?', abstained=True),
    ]
    with httpx.Client(base_url='http://test', transport=httpx.MockTransport(send),
                      headers={'Authorization': 'Bearer test-token'}) as client:
        report = run_cases(client, cases, policy_id=1)
    assert report.pass_rate == .5
    assert report.results[1].issues == ['HTTP 503']
    assert regressions(report)
    assert not regressions(report, min_pass_rate=.5)


def test_gate_detects_previously_passing_case_and_latency():
    baseline = Report(results=[Result(id='icu', elapsed_ms=80, issues=[])])
    report = Report(results=[Result(id='icu', elapsed_ms=110, issues=['expected quote text missing'])])
    assert regressions(report, min_pass_rate=0, max_p95_ms=100, baseline=baseline) == [
        'p95 110 ms exceeds 100 ms',
        'Previously passing case failed: icu',
    ]
