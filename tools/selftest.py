"""Harness self-test: scores two invented reviewers so you can see the table
before spending a single review on a real one.

    python3 tools/selftest.py

These numbers say nothing about Proofline or any other tool. They only prove
the fixtures, the matcher and the scoring script agree with each other: the
"perfect" reviewer catches everything with no noise, the "noisy" one catches
half and comments on everything.
"""
from __future__ import annotations

import sys
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parent.parent))

import json
import shutil
from pathlib import Path

from score import ROOT, load_fixtures
from score import score, to_markdown

OUT = ROOT / "results" / "selftest"


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    for index, fixture in enumerate(load_fixtures()):
        perfect = [{"file": fixture.file, "line": fixture.line, "message": f"{fixture.klass} risk"}]
        noisy = []
        if index % 2 == 0:
            noisy.append({"file": fixture.file, "line": fixture.line, "message": "possible issue"})
        noisy.append({"file": fixture.file, "line": 1, "message": "add a docstring"})
        for reviewer, findings in (("perfect", perfect), ("noisy", noisy)):
            d = OUT / reviewer / fixture.id
            d.mkdir(parents=True, exist_ok=True)
            (d / "run-1.json").write_text(
                json.dumps(
                    {
                        "reviewer": reviewer,
                        "fixture": fixture.id,
                        "run": 1,
                        "findings": findings,
                        "tokens": None,
                        "seconds": 1.0,
                        "error": None,
                    }
                )
            )
    summary = score(OUT)
    (ROOT / "results" / "selftest-summary.json").write_text(json.dumps(summary, indent=2))
    print(to_markdown(summary))


if __name__ == "__main__":
    main()
