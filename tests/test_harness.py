import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from score import CLASSES, is_match, load_fixtures, score, to_markdown


def added_line_numbers(diff: str) -> dict[str, set[int]]:
    """New-file line numbers of every added line, per file."""
    out: dict[str, set[int]] = {}
    current = None
    new_line = 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            current = raw[4:].strip()
            if current.startswith("b/"):
                current = current[2:]
            out.setdefault(current, set())
            continue
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw)
        if m:
            new_line = int(m.group(1))
            continue
        if current is None:
            continue
        if raw.startswith("+") and not raw.startswith("+++"):
            out[current].add(new_line)
            new_line += 1
        elif raw.startswith("-") and not raw.startswith("---"):
            continue
        else:
            new_line += 1
    return out


def write_run(root, reviewer, fixture_id, run, findings, tokens=None, seconds=None):
    d = root / reviewer / fixture_id
    d.mkdir(parents=True, exist_ok=True)
    (d / f"run-{run}.json").write_text(
        json.dumps(
            {
                "reviewer": reviewer,
                "fixture": fixture_id,
                "run": run,
                "findings": findings,
                "tokens": tokens,
                "seconds": seconds,
                "error": None,
            }
        )
    )


def test_every_fixture_has_a_complete_label():
    fixtures = load_fixtures()
    assert len(fixtures) == 6
    assert len({f.id for f in fixtures}) == 6
    for f in fixtures:
        assert f.id.startswith("pr-")
        assert f.klass in CLASSES
        assert f.file.endswith(".py")
        assert f.line > 0
        assert f.changed_lines > 0
        assert f.keywords, f"{f.id} needs keywords, or a reviewer cannot be matched by message"
        assert f.why.strip(), f"{f.id} needs a stated reason"


def test_each_fixture_is_a_different_class_and_all_classes_are_covered():
    classes = [f.klass for f in load_fixtures()]
    assert len(classes) == len(set(classes))
    assert set(classes) == set(CLASSES)


def test_patch_applies_and_the_label_points_at_an_added_line():
    for fixture in load_fixtures():
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / fixture.id
            shutil.copytree(fixture.path / "code", target)
            subprocess.run(["git", "apply", "--check", str(fixture.path / "patch.diff")], cwd=target, check=True)
            subprocess.run(["git", "apply", str(fixture.path / "patch.diff")], cwd=target, check=True)
            patched = (target / fixture.file).read_text().splitlines()
            assert fixture.line <= len(patched), f"{fixture.id}: label line past end of file"
            added = added_line_numbers((fixture.path / "patch.diff").read_text())
            assert fixture.file in added, f"{fixture.id}: label file is not in the diff"
            assert fixture.line in added[fixture.file], (
                f"{fixture.id}: label line {fixture.line} is not a line the pull request added"
            )


def test_match_by_line_window():
    fixture = next(f for f in load_fixtures() if f.id == "pr-01-race-condition")
    assert is_match({"file": fixture.file, "line": fixture.line, "message": "looks fine"}, fixture)
    assert is_match({"file": "app/" + fixture.file.split("/")[-1], "line": fixture.line + 2, "message": ""}, fixture)


def test_match_by_keyword_requires_the_right_file():
    fixture = next(f for f in load_fixtures() if f.id == "pr-02-missing-authz")
    assert is_match({"file": fixture.file, "line": 1, "message": "Missing authorisation check (IDOR)"}, fixture)
    assert not is_match({"file": "app/other.py", "line": 1, "message": "Missing authorisation check"}, fixture)


def test_unrelated_finding_counts_as_a_false_positive():
    fixture = next(f for f in load_fixtures() if f.id == "pr-04-sql-n-plus-one")
    assert not is_match({"file": fixture.file, "line": 1, "message": "Consider adding a docstring"}, fixture)


def test_scoring_counts_false_positives_per_100_lines_and_variance(tmp_path):
    fixture = next(f for f in load_fixtures() if f.id == "pr-01-race-condition")
    write_run(tmp_path, "demo", fixture.id, 1, [{"file": fixture.file, "line": fixture.line, "message": "race"}])
    write_run(
        tmp_path,
        "demo",
        fixture.id,
        2,
        [
            {"file": fixture.file, "line": fixture.line, "message": "race"},
            {"file": fixture.file, "line": 1, "message": "naming"},
        ],
    )
    summary = score(tmp_path)
    demo = summary["reviewers"]["demo"]
    assert demo["caught_any_run"] == 1
    assert demo["runs_per_fixture"][fixture.id] == "2/2"
    assert demo["false_positives"] == 1
    assert demo["false_positives_per_100_lines"] == round(1 / (fixture.changed_lines / 100), 2)
    assert demo["detection_by_class"]["race_condition"] == 1.0
    assert "pr-01-race-condition" in to_markdown(summary) or "Fixtures caught" in to_markdown(summary)


def test_empty_results_produce_a_helpful_message(tmp_path):
    summary = score(tmp_path)
    assert summary["reviewers"] == {}
    assert "No runs yet" in to_markdown(summary)
