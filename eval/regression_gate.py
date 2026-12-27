import argparse
import math
from pathlib import Path

from .run_eval import Report


def regressions(report, min_pass_rate=1.0, max_p95_ms=None, baseline=None):
    failures = []
    if report.pass_rate < min_pass_rate:
        failures.append(f'Pass rate {report.pass_rate:.1%} below {min_pass_rate:.1%}')
    if max_p95_ms is not None and report.p95_ms > max_p95_ms:
        failures.append(f'p95 {report.p95_ms:.0f} ms exceeds {max_p95_ms:g} ms')
    if baseline is not None:
        current = {result.id: result for result in report.results}
        previous = {result.id: result for result in baseline.results}
        if current.keys() != previous.keys():
            failures.append('Baseline and current case IDs differ')
        else:
            for case_id, result in current.items():
                if result.issues and not previous[case_id].issues:
                    failures.append(f'Previously passing case failed: {case_id}')
    return failures


def read_report(path):
    report = Report.model_validate_json(path.read_bytes())
    if len({result.id for result in report.results}) != len(report.results):
        raise ValueError('Report contains duplicate case IDs.')
    return report


def main():
    parser = argparse.ArgumentParser(description='Check evaluation results against regression thresholds.')
    parser.add_argument('report', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--min-pass-rate', type=float, default=1.0)
    parser.add_argument('--max-p95-ms', type=float)
    args = parser.parse_args()
    if not 0 <= args.min_pass_rate <= 1:
        parser.error('--min-pass-rate must be between 0 and 1.')
    if args.max_p95_ms is not None and (not math.isfinite(args.max_p95_ms) or args.max_p95_ms <= 0):
        parser.error('--max-p95-ms must be positive and finite.')
    try:
        report = read_report(args.report)
        baseline = read_report(args.baseline) if args.baseline else None
    except (OSError, ValueError) as exc:
        parser.error(f'Invalid report: {exc}')
    failures = regressions(report, args.min_pass_rate, args.max_p95_ms, baseline)
    for failure in failures:
        print(failure)
    if not failures:
        print(f'Regression gate passed ({report.pass_rate:.1%}, p95 {report.p95_ms:.0f} ms)')
    return int(bool(failures))


if __name__ == '__main__':
    raise SystemExit(main())
