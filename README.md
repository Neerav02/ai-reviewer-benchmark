# AI code reviewer benchmark

Six small pull requests, each with one planted defect of a different class, run through several AI code reviewers so the reviewers can be compared on the same inputs instead of on marketing claims.

This is the application project for Proofline's Software Engineering Intern role. It is deliberately small: the point is a measurement you can defend, not a large system.

## What it measures

For each reviewer, four things:

1. **Detection, by defect class.** Of the six planted defects, how many it found, split by class. A reviewer that only spots style problems looks fine on a total and bad here.
2. **False positives per 100 changed lines.** Every finding that does not match a planted defect counts against the reviewer. A tool that comments on everything catches everything and is useless.
3. **Cost and time.** Tokens and wall-clock seconds per review, when the tool reports them.
4. **Stability.** The same fixture reviewed three times, reported as "caught in 2 of 3". A finding that appears once in three runs is a coin flip, not a capability.

## The six fixtures

| Fixture | Class | The defect |
| --- | --- | --- |
| pr-01-race-condition | race_condition | Read, modify, write on a credit balance with no lock, so two requests overwrite each other |
| pr-02-missing-authz | missing_authz | Invoice fetched by id with no ownership check (IDOR) |
| pr-03-unhandled-error | unhandled_error | Order committed as `pending`, then the payment call throws and nothing marks it failed |
| pr-04-sql-n-plus-one | sql_n_plus_one | One query per order inside a loop |
| pr-05-input-validation | missing_validation | `page_size` used as a divisor with no bounds check, so zero is a 500 |
| pr-06-timezone-boundary | timezone_boundary | Day window built from a naive datetime against a `timestamptz` column |

Each fixture holds `code/` (the code before the change), `patch.diff` (the pull request under review) and `label.yaml` (the defect, its class, the file, the exact added line, and why it matters). The label line is computed from the patched file when the fixtures are built, not typed by hand.

## How it runs

```
pip install -r requirements.txt
python3 run.py --reviewers proofline --runs 1 --allow-paid
python3 score.py
```

`run.py` copies each fixture, applies its patch, sends the diff to every configured reviewer, and writes one JSON file per call under `results/raw/<reviewer>/<fixture>/run-<n>.json`. `score.py` matches findings against labels and writes `results/results.json` and `results/results.md`.

Reviewers are configured in `reviewers.yml`: Proofline is built in, any other tool with a JSON CLI is a config entry, and a tool you can only use through a web UI can be scored by dropping its findings into `results/manual/<reviewer>/<fixture>/run-<n>.json`.

## The matching rule

A finding counts for a fixture when it points at the right file and either lands within three lines of the planted defect or its text names the defect class. Both halves are required, which is what stops a reviewer from scoring by commenting everywhere. The rule is in `score.py` and has tests in `tests/test_harness.py`.

## Results

Run on 2026-12-22 (`--runs 1` per fixture): Proofline (`0.42.13`) via hosted GitHub Pull Request reviews (PRs #1–#6 on `Neerav02/ai-reviewer-benchmark`) and CodeRabbit CLI (`0.9.5`) via `run.py --reviewers coderabbit --runs 1`.

| Metric | coderabbit | proofline |
| --- | --- | --- |
| Fixtures caught (any run) | 5/6 | 6/6 |
| Detection, race_condition | 1.0 | 1.0 |
| Detection, missing_authz | 0.0 | 1.0 |
| Detection, unhandled_error | 1.0 | 1.0 |
| Detection, sql_n_plus_one | 1.0 | 1.0 |
| Detection, missing_validation | 1.0 | 1.0 |
| Detection, timezone_boundary | 1.0 | 1.0 |
| False positives | 1 | 1 |
| False positives per 100 changed lines | 1.06 | 1.06 |
| Tokens | not reported | not reported |
| Median seconds per review | 89.16 | 100.23 |

Notes from inspecting the raw findings:
- CodeRabbit caught 5 of 6 planted defects (including an unverified finding on `pr-06-timezone-boundary` that correctly identified the naive-datetime boundary risk) and missed the IDOR in `pr-02-missing-authz` (`0` findings). Its 1 counted false positive was a secondary check on `pr-01-race-condition` (`amount <= 0`).
- Proofline caught all 6 planted defects across all 6 PRs. On `pr-01-race-condition` it also flagged `amount <= 0`; on `pr-02` through `pr-06` it emitted a second finding noting that editing `fixtures/*/code/` in-repo duplicates `patch.diff` and breaks `tests/test_harness.py` (counted as 1 false positive on `pr-04` and matched by keyword substring on the others).
- Stability (`--runs 3`) was not run to stay within the 10-review hosted trial (6 of 10 used).

`python3 tools/selftest.py` scores two invented reviewers to prove the harness works before you spend a review on a real one. Its table is not a result about any product and is not meant to be pasted above.

## What this benchmark does not prove

Six fixtures is a small sample, and I wrote the defects myself, which means the set leans towards the bugs I already know how to look for. A reviewer could score badly here and still be useful on a real codebase, and one could score well by being tuned to exactly this kind of textbook defect. Detection is also not the same as a useful comment: a reviewer that names the file and line but not the mechanism is less useful than the table suggests. The numbers compare behaviour on six diffs on one day, and the honest claim is that, nothing larger.

## Tests

```
python3 -m pytest -q
```

The tests check that every fixture applies cleanly, that each label points at a line the pull request actually added, that the matcher behaves on true positives, misses and noise, and that the false-positive arithmetic is right. They exist so the table can be trusted without reading the harness line by line.
