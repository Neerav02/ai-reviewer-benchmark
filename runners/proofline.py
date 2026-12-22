"""Proofline adapter.

Proofline installs from https://proofline.sh and is driven through its CLI. The
flag names move between releases, so the command lives in reviewers.yml and
this adapter assumes only one thing: the output is JSON containing findings.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import time
from pathlib import Path

from runners.adapter import Adapter, Finding, ReviewResult

DEFAULT_COMMAND = "proofline review --diff patch.diff --format json"


class ProoflineAdapter(Adapter):
    name = "proofline"
    costs_money = True

    def __init__(self, command: str = DEFAULT_COMMAND, timeout: int = 300):
        self.command = command
        self.timeout = timeout

    def review(self, fixture_dir: Path, patched_dir: Path, run: int) -> ReviewResult:
        started = time.time()
        try:
            proc = subprocess.run(
                shlex.split(self.command), cwd=patched_dir, capture_output=True, text=True, timeout=self.timeout
            )
        except FileNotFoundError:
            return ReviewResult(self.name, fixture_dir.name, run, [], error="proofline CLI not found on PATH")
        except subprocess.TimeoutExpired:
            return ReviewResult(
                self.name, fixture_dir.name, run, [], seconds=round(time.time() - started, 2),
                error=f"timed out after {self.timeout}s",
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
            return ReviewResult(self.name, fixture_dir.name, run, [], seconds=seconds, error="output was not JSON")
        usage = payload.get("usage") if isinstance(payload, dict) else None
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        return ReviewResult(
            self.name, fixture_dir.name, run, parse_findings(payload), seconds=seconds,
            tokens=tokens,
        )


def parse_findings(payload) -> list[Finding]:
    """Accepts either a bare list or {"findings": [...]}."""
    if isinstance(payload, dict):
        items = payload.get("findings") or payload.get("comments") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_line = item.get("line") if item.get("line") is not None else item.get("start_line")
        line = raw_line if isinstance(raw_line, int) and not isinstance(raw_line, bool) else None
        out.append(
            Finding(
                file=str(item.get("file") or item.get("path") or ""),
                line=line,
                message=str(item.get("message") or item.get("body") or "").strip(),
                severity=item.get("severity"),
                raw=item,
            )
        )
    return out
