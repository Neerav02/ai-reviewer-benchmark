"""Fixtures, labels, matching and the results table.

    python3 score.py

Reads results/raw/**/run-*.json, matches every finding against its fixture's
label, and writes results/results.json and results/results.md.
"""
from __future__ import annotations

import json
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
RESULTS = ROOT / "results"
LINE_TOLERANCE = 3

CLASSES = (
    "race_condition",
    "missing_authz",
    "unhandled_error",
    "sql_n_plus_one",
    "missing_validation",
    "timezone_boundary",
)


@dataclass
class Fixture:
    id: str
    path: Path
    title: str
    klass: str
    file: str
    line: int
    changed_lines: int
    keywords: list[str]
    why: str


def load_fixture(path: Path) -> Fixture:
    data = yaml.safe_load((path / "label.yaml").read_text())
    for key in ("id", "title", "class", "file", "line", "changed_lines"):
        if key not in data:
            raise ValueError(f"{path.name}/label.yaml is missing {key}")
    if data["class"] not in CLASSES:
        raise ValueError(f"{path.name}: unknown class {data['class']!r}")
    return Fixture(
        id=data["id"],
        path=path,
        title=data["title"],
        klass=data["class"],
        file=data["file"],
        line=int(data["line"]),
        changed_lines=int(data["changed_lines"]),
        keywords=[str(k).lower() for k in data.get("keywords", [])],
        why=data.get("why", ""),
    )


def load_fixtures(root: Path = FIXTURES) -> list[Fixture]:
    dirs = sorted(p for p in root.iterdir() if p.is_dir() and (p / "label.yaml").exists())
    return [load_fixture(p) for p in dirs]


def file_matches(finding_file: str, label_file: str) -> bool:
    if not finding_file:
        return False
    a = finding_file.replace("\\", "/").lstrip("./")
    b = label_file.replace("\\", "/").lstrip("./")
    return a == b or a.endswith("/" + b) or Path(a).name == Path(b).name


def is_match(finding: dict, fixture: Fixture, tolerance: int = LINE_TOLERANCE) -> bool:
    """Right file, and either close enough on the line or naming the defect.

    Both halves are required, so a reviewer that dumps one comment on every
    file scores nothing.
    """
    if not file_matches(finding.get("file", ""), fixture.file):
        return False
    line = finding.get("line")
    if isinstance(line, int) and abs(line - fixture.line) <= tolerance:
        return True
    message = (finding.get("message") or "").lower()
    return any(keyword in message for keyword in fixture.keywords)


def load_runs(root: Path) -> dict[str, dict[str, list[dict]]]:
    runs: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for path in sorted(root.glob("*/*/run-*.json")):
        runs[path.parent.parent.name][path.parent.name].append(json.loads(path.read_text()))
    return runs


def score(root: Path = RESULTS / "raw") -> dict:
    fixtures = load_fixtures()
    by_id = {f.id: f for f in fixtures}
    summary = {"reviewers": {}, "fixtures": [f.id for f in fixtures]}

    for reviewer, per_fixture in load_runs(root).items():
        caught_runs: dict[str, int] = {}
        total_runs: dict[str, int] = {}
        false_positives = 0
        changed_lines = 0
        tokens: list[int] = []
        seconds: list[float] = []
        errors: list[str] = []
        for fixture_id, run_list in per_fixture.items():
            fixture = by_id.get(fixture_id)
            if fixture is None:
                continue
            changed_lines += fixture.changed_lines
            caught = 0
            for run in run_list:
                if run.get("error"):
                    errors.append(f"{fixture_id}: {run['error'][:120]}")
                if run.get("tokens"):
                    tokens.append(run["tokens"])
                if run.get("seconds"):
                    seconds.append(run["seconds"])
                hits = 0
                for finding in run.get("findings", []):
                    if is_match(finding, fixture):
                        hits += 1
                    else:
                        false_positives += 1
                if hits:
                    caught += 1
            caught_runs[fixture_id] = caught
            total_runs[fixture_id] = len(run_list)

        detection_by_class = {}
        for klass in CLASSES:
            ids = [f.id for f in fixtures if f.klass == klass]
            if ids:
                detection_by_class[klass] = round(
                    sum(1 for i in ids if caught_runs.get(i, 0) > 0) / len(ids), 3
                )

        summary["reviewers"][reviewer] = {
            "fixtures_scored": len(caught_runs),
            "caught_any_run": sum(1 for v in caught_runs.values() if v > 0),
            "detection_by_class": detection_by_class,
            "false_positives": false_positives,
            "changed_lines": changed_lines,
            "false_positives_per_100_lines": round(false_positives / (changed_lines / 100), 2) if changed_lines else None,
            "tokens_total": sum(tokens) if tokens else None,
            "seconds_median": round(statistics.median(seconds), 2) if seconds else None,
            "runs_per_fixture": {k: f"{caught_runs[k]}/{total_runs[k]}" for k in caught_runs},
            "errors": errors,
        }
    return summary


def to_markdown(summary: dict) -> str:
    reviewers = list(summary["reviewers"])
    if not reviewers:
        return "No runs yet. Run `python3 run.py --reviewers proofline --runs 1 --allow-paid` first."
    lines = ["| Metric | " + " | ".join(reviewers) + " |", "| --- | " + " | ".join("---" for _ in reviewers) + " |"]

    def row(label, fn):
        lines.append("| " + label + " | " + " | ".join(str(fn(summary["reviewers"][r])) for r in reviewers) + " |")

    row("Fixtures caught (any run)", lambda r: f"{r['caught_any_run']}/{r['fixtures_scored']}")
    for klass in CLASSES:
        if any(klass in summary["reviewers"][r]["detection_by_class"] for r in reviewers):
            row(f"Detection, {klass}", lambda r, k=klass: r["detection_by_class"].get(k, "n/a"))
    row("False positives", lambda r: r["false_positives"])
    row("False positives per 100 changed lines", lambda r: r["false_positives_per_100_lines"])
    row("Tokens", lambda r: r["tokens_total"] if r["tokens_total"] is not None else "not reported")
    row("Median seconds per review", lambda r: r["seconds_median"])
    return "\n".join(lines)


def main() -> int:
    summary = score()
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "results.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    table = to_markdown(summary)
    (RESULTS / "results.md").write_text(table + "\n", encoding="utf-8", newline="\n")
    print(table)
    for reviewer, data in summary["reviewers"].items():
        print(f"\n{reviewer}: runs per fixture {data['runs_per_fixture']}")
        for error in data["errors"][:5]:
            print(f"  error: {error}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
