import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from run import prepare
from runners.adapter import CliJsonAdapter
from runners.proofline import ProoflineAdapter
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
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            target = Path(tmp) / fixture.id
            shutil.copytree(fixture.path / "code", target)
            if not (target / ".git").exists():
                subprocess.run(["git", "init", "-q"], cwd=target, check=True)
                subprocess.run(["git", "config", "user.email", "bench@example.com"], cwd=target, check=True)
                subprocess.run(["git", "config", "user.name", "benchmark"], cwd=target, check=True)
                subprocess.run(["git", "add", "-A"], cwd=target, check=True)
                subprocess.run(["git", "commit", "-qm", "base"], cwd=target, check=True)
            subprocess.run(["git", "apply", "--check", str(fixture.path / "patch.diff")], cwd=target, check=True)
            subprocess.run(["git", "apply", str(fixture.path / "patch.diff")], cwd=target, check=True)
            patched = (target / fixture.file).read_text().splitlines()
            assert fixture.line <= len(patched), f"{fixture.id}: label line past end of file"
            added = added_line_numbers((fixture.path / "patch.diff").read_text())
            assert fixture.file in added, f"{fixture.id}: label file is not in the diff"
            assert fixture.line in added[fixture.file], (
                f"{fixture.id}: label line {fixture.line} is not a line the pull request added"
            )


def test_prepare_creates_isolated_git_repo_and_copies_patch(tmp_path):
    fixture = next(f for f in load_fixtures() if f.id == "pr-01-race-condition")
    patched_dir = prepare(fixture.path, tmp_path)
    assert (patched_dir / ".git").is_dir()
    assert (patched_dir / "patch.diff").is_file()
    candidate = patched_dir / "fixtures" / fixture.id / "code" / fixture.file
    patched_file = candidate if candidate.exists() else patched_dir / fixture.file
    patched_lines = patched_file.read_text().splitlines()
    assert fixture.line <= len(patched_lines)


def test_cli_json_adapter_parses_ndjson_and_skips_status_events(tmp_path, monkeypatch):
    ndjson_stdout = "\n".join(
        [
            json.dumps({"type": "heartbeat"}),
            json.dumps(
                {
                    "type": "finding",
                    "fileName": "app/routes.py",
                    "startLine": 37,
                    "comment": "Race condition in credit balance update",
                    "severity": "major",
                }
            ),
            json.dumps({"type": "complete", "status": "ok"}),
        ]
    )

    class FakeProc:
        returncode = 0
        stdout = ndjson_stdout
        stderr = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: FakeProc())
    adapter = CliJsonAdapter(
        name="coderabbit",
        command="coderabbit review --agent --uncommitted",
        file_keys=["fileName", "file", "path"],
        line_keys=["startLine", "line", "start_line"],
        message_keys=["comment", "message", "body"],
    )
    result = adapter.review(Path("fixtures/pr-01-race-condition"), tmp_path, 1)
    assert result.error is None
    assert len(result.findings) == 1
    assert result.findings[0].file == "app/routes.py"
    assert result.findings[0].line == 37
    assert result.findings[0].severity == "major"


def test_proofline_adapter_handles_null_usage(tmp_path, monkeypatch):
    class FakeProc:
        returncode = 0
        stdout = json.dumps({"findings": [], "usage": None})
        stderr = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: FakeProc())
    adapter = ProoflineAdapter()
    result = adapter.review(Path("fixtures/pr-01-race-condition"), tmp_path, 1)
    assert result.error is None
    assert result.tokens is None
    assert result.findings == []


def test_proofline_adapter_parses_v1_review_result_schema(tmp_path, monkeypatch):
    payload = {
        "schema": "proofline.review-result.v1",
        "outcome": "COMPLETED",
        "review_url": "https://proofline.sh/r/1",
        "review": {
            "code_assessment": {
                "findings": [
                    {
                        "id": "f1",
                        "severity": "SERIOUS",
                        "risk_domain": "concurrency",
                        "claim": "Balance read-modify-write happens without a lock.",
                        "impact": "Concurrent requests can overspend credits.",
                        "remediation": "Use SELECT ... FOR UPDATE.",
                        "evidence_refs": [
                            {
                                "kind": "repository_file",
                                "repository_path": "app/routes.py",
                                "start_line": 37,
                                "label": "app/routes.py:37",
                                "provenance_status": "VERIFIED_REPOSITORY_READ",
                            }
                        ],
                    }
                ]
            },
            "assessments": [],
        },
    }

    class FakeProc:
        returncode = 0
        stdout = json.dumps(payload)
        stderr = ""

    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: FakeProc())
    adapter = ProoflineAdapter()
    result = adapter.review(Path("fixtures/pr-01-race-condition"), tmp_path, 1)
    assert result.error is None
    assert len(result.findings) == 1
    assert result.findings[0].file == "app/routes.py"
    assert result.findings[0].line == 37
    assert result.findings[0].severity == "SERIOUS"
    assert "without a lock" in result.findings[0].message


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
