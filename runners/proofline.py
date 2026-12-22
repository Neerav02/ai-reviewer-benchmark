"""Proofline adapter.

Proofline installs from https://proofline.sh and is driven through its CLI. The
flag names move between releases, so the command lives in reviewers.yml and
this adapter assumes only one thing: the output is JSON containing findings.
"""
from __future__ import annotations

import json
import shlex
import shutil
import subprocess
import time
from pathlib import Path

from runners.adapter import Adapter, Finding, ReviewResult

DEFAULT_COMMAND = "proofline review --json"


def _resolve_command(command: str) -> list[str]:
    parts = shlex.split(command)
    if parts and parts[0] == "proofline" and shutil.which("proofline") is None:
        local_bin = Path.home() / ".local" / "bin" / "proofline.exe"
        if local_bin.is_file():
            parts[0] = str(local_bin)
    return parts


class ProoflineAdapter(Adapter):
    name = "proofline"
    costs_money = True

    def __init__(self, command: str = DEFAULT_COMMAND, timeout: int = 1200):
        self.command = command
        self.timeout = timeout

    def review(self, fixture_dir: Path, patched_dir: Path, run: int) -> ReviewResult:
        started = time.time()
        try:
            proc = subprocess.run(
                _resolve_command(self.command), cwd=patched_dir, capture_output=True, text=True, timeout=self.timeout
            )
        except FileNotFoundError:
            return ReviewResult(self.name, fixture_dir.name, run, [], error="proofline CLI not found on PATH")
        except subprocess.TimeoutExpired:
            return ReviewResult(
                self.name, fixture_dir.name, run, [], seconds=round(time.time() - started, 2),
                error=f"timed out after {self.timeout}s",
            )
        seconds = round(time.time() - started, 2)
        payload = None
        if proc.stdout.strip():
            try:
                payload = json.loads(proc.stdout)
            except json.JSONDecodeError:
                payload = None
        if proc.returncode != 0 and payload is None:
            return ReviewResult(
                self.name, fixture_dir.name, run, [], seconds=seconds,
                error=(proc.stderr or proc.stdout or "").strip()[:400],
            )
        if payload is None:
            return ReviewResult(self.name, fixture_dir.name, run, [], seconds=seconds, error="output was not JSON")
        usage = payload.get("usage") if isinstance(payload, dict) else None
        tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
        findings = parse_findings(payload)
        error = _extract_review_error(payload) if not findings else None
        if error is None and proc.returncode != 0 and not findings:
            error = (proc.stderr or "").strip()[:400] or f"exited {proc.returncode}"
        return ReviewResult(
            self.name, fixture_dir.name, run, findings, seconds=seconds,
            tokens=tokens, error=error,
        )


def _extract_review_error(payload) -> str | None:
    if not isinstance(payload, dict):
        return None
    outcome = payload.get("outcome")
    if outcome not in ("FAILED", "INCOMPLETE", "STOPPED"):
        return None
    review = payload.get("review") or {}
    causes = review.get("counted_incomplete_causes") or review.get("incomplete_causes") or []
    if causes:
        return f"{outcome}: {', '.join(str(c) for c in causes)}"[:400]
    code_assessment = review.get("code_assessment") or {}
    reasons = code_assessment.get("reason_codes") or []
    if reasons:
        return f"{outcome}: {', '.join(str(r) for r in reasons)}"[:400]
    return f"proofline review ended with outcome {outcome}"


def _extract_location(item: dict) -> tuple[str, int | None]:
    file_value = str(item.get("file") or item.get("path") or "")
    raw_line = item.get("line") if item.get("line") is not None else item.get("start_line")
    line = raw_line if isinstance(raw_line, int) and not isinstance(raw_line, bool) else None
    if file_value:
        return file_value, line
    refs = item.get("evidence_refs") or []
    if isinstance(refs, list):
        # Prefer repository_file refs that carry both a path and a start_line.
        ordered = sorted(
            (r for r in refs if isinstance(r, dict) and r.get("repository_path")),
            key=lambda r: (
                0 if r.get("kind") == "repository_file" else 1,
                0 if isinstance(r.get("start_line"), int) and not isinstance(r.get("start_line"), bool) else 1,
            ),
        )
        if ordered:
            ref = ordered[0]
            ref_line = ref.get("start_line")
            return (
                str(ref["repository_path"]),
                ref_line if isinstance(ref_line, int) and not isinstance(ref_line, bool) else None,
            )
    return "", line


def _extract_message(item: dict) -> str:
    direct = item.get("message") or item.get("body")
    if direct:
        return str(direct).strip()
    parts = [str(item[k]).strip() for k in ("claim", "impact", "remediation") if item.get(k)]
    return " ".join(parts).strip()


def parse_findings(payload) -> list[Finding]:
    """Accepts proofline.review-result.v1, {"findings": [...]}, or a bare list."""
    if isinstance(payload, dict) and isinstance(payload.get("review"), dict):
        review = payload["review"]
        items: list = []
        code_assessment = review.get("code_assessment")
        if isinstance(code_assessment, dict) and isinstance(code_assessment.get("findings"), list):
            items.extend(code_assessment["findings"])
        for assessment in review.get("assessments") or []:
            if isinstance(assessment, dict) and isinstance(assessment.get("findings"), list):
                items.extend(assessment["findings"])
    elif isinstance(payload, dict):
        items = payload.get("findings") or payload.get("comments") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        file_value, line = _extract_location(item)
        out.append(
            Finding(
                file=file_value,
                line=line,
                message=_extract_message(item),
                severity=item.get("severity"),
                raw=item,
            )
        )
    return out
