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
    manual_root = ROOT / "results" / "manual"
    adapters: list[Adapter] = []
    for name in names:
        if name == "proofline":
            command = (configured.get("proofline") or {}).get("command")
            adapters.append(ProoflineAdapter(command) if command else ProoflineAdapter())
        elif name == "manual":
            if (manual_root / "manual").is_dir() or not manual_root.is_dir():
                adapters.append(FindingsFileAdapter("manual", manual_root))
            else:
                subdirs = sorted(p for p in manual_root.iterdir() if p.is_dir())
                if subdirs:
                    for sub in subdirs:
                        adapters.append(FindingsFileAdapter(sub.name, manual_root))
                else:
                    adapters.append(FindingsFileAdapter("manual", manual_root))
        elif (manual_root / name).is_dir() and name not in configured:
            adapters.append(FindingsFileAdapter(name, manual_root))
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


def _origin_info() -> tuple[str | None, str | None]:
    url_proc = subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=ROOT, capture_output=True, text=True
    )
    url = url_proc.stdout.strip() if url_proc.returncode == 0 else ""
    sha_proc = subprocess.run(
        ["git", "rev-parse", "--verify", "refs/remotes/origin/main"],
        cwd=ROOT, capture_output=True, text=True,
    )
    if sha_proc.returncode != 0:
        sha_proc = subprocess.run(
            ["git", "rev-parse", "--verify", "@{u}"], cwd=ROOT, capture_output=True, text=True
        )
    sha = sha_proc.stdout.strip() if sha_proc.returncode == 0 else ""
    return (url or None), (sha or None)


def prepare(fixture_path: Path, workdir: Path) -> Path:
    target = workdir / fixture_path.name
    patch_src = fixture_path / "patch.diff"
    origin_url, origin_sha = _origin_info()
    if origin_url and origin_sha and (ROOT / ".git").exists():
        # Clone from the pushed base commit so remote reviewers (Proofline) can fetch
        # base_commit_sha from GitHub while reviewing the fixture's uncommitted diff.
        subprocess.run(["git", "clone", "--quiet", "--no-checkout", str(ROOT), str(target)], check=True)
        subprocess.run(["git", "remote", "set-url", "origin", origin_url], cwd=target, check=True)
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", origin_sha], cwd=target, check=True)
        subprocess.run(
            ["git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"],
            cwd=target, check=True,
        )
        subprocess.run(["git", "checkout", "-q", "-B", "main", origin_sha], cwd=target, check=True)
        subprocess.run(
            ["git", "branch", "--set-upstream-to=origin/main", "main"],
            cwd=target, check=True, capture_output=True,
        )
        rel_code = fixture_path.relative_to(ROOT).as_posix() + "/code"
        subprocess.run(
            ["git", "apply", "--whitespace=nowarn", f"--directory={rel_code}", str(patch_src)],
            cwd=target, check=True,
        )
        shutil.copy2(patch_src, target / "patch.diff")
        return target

    shutil.copytree(fixture_path / "code", target)
    if not (target / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=target, check=True)
        subprocess.run(["git", "config", "user.email", "bench@example.com"], cwd=target, check=True)
        subprocess.run(["git", "config", "user.name", "benchmark"], cwd=target, check=True)
        subprocess.run(["git", "branch", "-M", "main"], cwd=target, check=True)
        subprocess.run(["git", "add", "-A"], cwd=target, check=True)
        subprocess.run(["git", "commit", "-qm", "base"], cwd=target, check=True)
        origin = origin_url or "https://example.invalid/benchmark/repo.git"
        subprocess.run(["git", "remote", "add", "origin", origin], cwd=target, check=True)
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], cwd=target, check=True)
        subprocess.run(
            ["git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"],
            cwd=target, check=True,
        )
        subprocess.run(
            ["git", "branch", "--set-upstream-to=origin/main", "main"],
            cwd=target, check=True, capture_output=True,
        )
    subprocess.run(
        ["git", "apply", "--whitespace=nowarn", str(patch_src)], cwd=target, check=True
    )
    shutil.copy2(patch_src, target / "patch.diff")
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
        if not fixtures:
            sys.exit(f"Unknown fixture: {args.only}")

    for adapter in adapters:
        for fixture in fixtures:
            for run in range(1, args.runs + 1):
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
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
