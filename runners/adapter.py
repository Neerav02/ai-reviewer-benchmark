"""The contract every reviewer adapter implements, plus the two generic ones.

An adapter takes a patched fixture directory and returns findings. Nothing in
here calls a model; each adapter shells out to a tool's own CLI and parses what
it prints.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Finding:
    file: str
    message: str
    line: int | None = None
    severity: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class ReviewResult:
    reviewer: str
    fixture: str
    run: int
    findings: list[Finding]
    tokens: int | None = None
    seconds: float | None = None
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "reviewer": self.reviewer,
            "fixture": self.fixture,
            "run": self.run,
            "tokens": self.tokens,
            "seconds": self.seconds,
            "error": self.error,
            "findings": [
                {
                    "file": f.file,
                    "line": f.line,
                    "message": f.message,
                    "severity": f.severity,
                    "raw": f.raw,
                }
                for f in self.findings
            ],
        }


class Adapter:
    """Subclasses set name and implement review()."""

    name = "adapter"
    #: True when a call spends a paid quota or real money.
    costs_money = False

    def review(self, fixture_dir: Path, patched_dir: Path, run: int) -> ReviewResult:  # pragma: no cover
        raise NotImplementedError


class CliJsonAdapter(Adapter):
    """Any reviewer whose CLI prints JSON.

    Configured in reviewers.yml, so a tool that renames a field needs a config
    change rather than a code change.
    """

    def __init__(self, name, command, file_keys=None, line_keys=None, message_keys=None, timeout=300):
        self.name = name
        self.command = command
        self.file_keys = file_keys or ["file", "path", "filename"]
        self.line_keys = line_keys or ["line", "start_line", "end_line"]
        self.message_keys = message_keys or ["message", "body", "description", "comment"]
        self.timeout = timeout

    def review(self, fixture_dir: Path, patched_dir: Path, run: int) -> ReviewResult:
        started = time.time()
        try:
            proc = subprocess.run(
                shlex.split(self.command), cwd=patched_dir, capture_output=True, text=True, timeout=self.timeout
            )
        except FileNotFoundError:
            return ReviewResult(self.name, fixture_dir.name, run, [], error=f"{self.name} CLI not found on PATH")
        except subprocess.TimeoutExpired:
            return ReviewResult(
                self.name, fixture_dir.name, run, [], seconds=round(time.time() - started, 2), error="timed out"
            )
        seconds = round(time.time() - started, 2)
        if proc.returncode != 0:
            return ReviewResult(
                self.name, fixture_dir.name, run, [], seconds=seconds,
                error=(proc.stderr or proc.stdout or "").strip()[:400],
            )
        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError:
            events = []
            for raw_line in proc.stdout.splitlines():
                stripped = raw_line.strip()
                if not stripped:
                    continue
                try:
                    events.append(json.loads(stripped))
                except json.JSONDecodeError:
                    return ReviewResult(
                        self.name, fixture_dir.name, run, [], seconds=seconds, error="output was not JSON"
                    )
            if not events:
                return ReviewResult(
                    self.name, fixture_dir.name, run, [], seconds=seconds, error="output was not JSON"
                )
            findings = self.parse(events)
            error = self._extract_stream_error(events) if not findings else None
            return ReviewResult(self.name, fixture_dir.name, run, findings, seconds=seconds, error=error)
        return ReviewResult(self.name, fixture_dir.name, run, self.parse(payload), seconds=seconds)

    _STATUS_EVENT_TYPES = {"heartbeat", "start", "progress", "status", "summary", "complete", "error"}

    def _extract_stream_error(self, events: list) -> str | None:
        for event in events:
            if not isinstance(event, dict):
                continue
            if event.get("type") == "error" and event.get("message"):
                return str(event["message"])[:400]
            if event.get("status") == "review_skipped":
                reason = event.get("reason") or event.get("message") or "review_skipped"
                return str(reason)[:400]
        return None

    def parse(self, payload) -> list[Finding]:
        items = payload.get("findings", payload) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            return []
        out = []
        for item in items:
            if not isinstance(item, dict):
                continue
            if isinstance(item.get("findings"), list):
                out.extend(self.parse(item["findings"]))
                continue
            event_type = item.get("type")
            if isinstance(event_type, str) and event_type.lower() in self._STATUS_EVENT_TYPES:
                continue
            file_value = next((str(item[k]) for k in self.file_keys if item.get(k)), "")
            line_value = next(
                (item[k] for k in self.line_keys if isinstance(item.get(k), int) and not isinstance(item.get(k), bool)),
                None,
            )
            message = next((str(item[k]) for k in self.message_keys if item.get(k)), "").strip()
            if not file_value and not message:
                continue
            out.append(
                Finding(
                    file=file_value,
                    line=line_value,
                    message=message,
                    severity=item.get("severity"),
                    raw=item,
                )
            )
        return out


class FindingsFileAdapter(Adapter):
    """A reviewer you can only use through a web UI.

    Drop its findings in results/manual/<reviewer>/<fixture>/run-<n>.json as
    [{"file": "...", "line": 12, "message": "..."}] and it joins the table.
    """

    def __init__(self, name: str, root: Path):
        self.name = name
        self.root = root

    def review(self, fixture_dir: Path, patched_dir: Path, run: int) -> ReviewResult:
        path = self.root / self.name / fixture_dir.name / f"run-{run}.json"
        if not path.exists():
            return ReviewResult(self.name, fixture_dir.name, run, [], error=f"no findings file at {path}")
        items = json.loads(path.read_text())
        findings = [
            Finding(
                file=str(i.get("file", "")),
                line=i.get("line") if isinstance(i.get("line"), int) else None,
                message=str(i.get("message", "")).strip(),
                severity=i.get("severity"),
                raw=i,
            )
            for i in items
            if isinstance(i, dict)
        ]
        return ReviewResult(self.name, fixture_dir.name, run, findings)
