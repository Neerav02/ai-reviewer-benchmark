"""Runs every fixture through every configured reviewer.

    python3 run.py --reviewers proofline --runs 1 --allow-paid
    python3 run.py --reviewers proofline,manual --runs 3 --allow-paid

One JSON file per call, under results/raw/<reviewer>/<fixture>/run-<n>.json,
so a failed run can be deleted without touching the rest.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from runners.adapter import Adapter, CliJsonAdapter, FindingsFileAdapter
from runners.proofline import ProoflineAdapter
from score import ROOT, load_fixtures

RAW = ROOT / "results" / "raw"


def build_adapters(names: list[str]) -> list[Adapter]:
    config_path = ROOT / "reviewers.yml"
    config = yaml.safe_load(config_path.read_text()) if config_path.exists() else {}
    configured = (config or {}).get("reviewers", {})
    adapters: list[Adapter] = []
    for name in names:
        if name == "proofline":
            command = (configured.get("proofline") or {}).get("command")
            adapters.append(ProoflineAdapter(command) if command else ProoflineAdapter())
        elif name == "manual":
            adapters.append(FindingsFileAdapter("manual", ROOT / "results" / "manual"))
        else:
            entry = configured.get(name)
            if not entry:
                sys.exit(f"{name!r} is not in reviewers.yml. Add its command there, or use proofline or manual.")
            adapters.append(
                CliJsonAdapter(
                    name=name,
                    command=entry["command"],
                    file_keys=entry.get("file_keys"),
                    line_keys=entry.get("line_keys"),
                    message_keys=entry.get("message_keys"),
                )
            )
    return adapters


def prepare(fixture_path: Path, workdir: Path) -> Path:
    target = workdir / fixture_path.name
    shutil.copytree(fixture_path / "code", target)
    subprocess.run(
        ["git", "apply", "--whitespace=nowarn", str(fixture_path / "patch.diff")], cwd=target, check=True
    )
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reviewers", default="proofline", help="comma separated")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--only", default=None, help="one fixture id, e.g. pr-01-race-condition")
    parser.add_argument("--allow-paid", action="store_true", help="required before spending any paid quota")
    args = parser.parse_args(argv)

    adapters = build_adapters([n.strip() for n in args.reviewers.split(",") if n.strip()])
    paid = [a.name for a in adapters if a.costs_money]
    if paid and not args.allow_paid:
        sys.exit(f"{', '.join(paid)} spends a paid quota or real money. Re-run with --allow-paid once you accept that.")

    fixtures = load_fixtures()
    if args.only:
        fixtures = [f for f in fixtures if f.id == args.only]

    for adapter in adapters:
        for fixture in fixtures:
            for run in range(1, args.runs + 1):
                with tempfile.TemporaryDirectory() as tmp:
                    patched = prepare(fixture.path, Path(tmp))
                    result = adapter.review(fixture.path, patched, run)
                dest = RAW / adapter.name / fixture.id
                dest.mkdir(parents=True, exist_ok=True)
                (dest / f"run-{run}.json").write_text(json.dumps(result.to_dict(), indent=2) + "\n")
                status = "error: " + result.error if result.error else f"{len(result.findings)} findings"
                print(f"{adapter.name:<12} {fixture.id:<24} run {run}: {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
