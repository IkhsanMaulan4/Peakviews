"""Fail when a pytest JUnit report holds fewer tests than expected, or a test that did not run.

pytest already fails on failures, errors and unexpected skips (tests/conftest.py). This catches what it cannot:
tests that are no longer collected, through a rename, a lost mark, a moved file or a changed option.

    python .github/scripts/check_tests.py test-results/offline.xml --min 396
"""

import argparse
import sys
import xml.etree.ElementTree as ET


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("report")
    parser.add_argument("--min", type=int, required=True, help="fewest tests this group may hold")
    args = parser.parse_args()

    suites = list(ET.parse(args.report).getroot().iter("testsuite"))
    counts = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
    print(f"{args.report}: {counts}, expected at least {args.min} tests")

    problems = []
    if counts["tests"] < args.min:
        problems.append(f"only {counts['tests']} tests, expected at least {args.min}")
    problems += [f"{counts[k]} {k}" for k in ("failures", "errors", "skipped") if counts[k]]
    for problem in problems:
        print(f"FAIL: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
