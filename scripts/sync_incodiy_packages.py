#!/usr/bin/env python3
"""Data-driven validator and packer for @incodiy/* upstream packages (REUSE_CATALOG.json)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess


DOMAIN_LEAK_RE = re.compile(r"\b(craftelist|ovenibu)\b", re.IGNORECASE)


def resolve_workspace_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def load_policies(catalog_path: Path) -> list[dict]:
    if not catalog_path.exists():
        raise FileNotFoundError(f"REUSE_CATALOG.json not found: {catalog_path}")
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    policies = data.get("package_policies")
    if not isinstance(policies, list) or not policies:
        raise ValueError("No package_policies entries found in REUSE_CATALOG.json")
    return policies


def check_domain_leaks(src_dir: Path) -> list[str]:
    leaks: list[str] = []
    if not src_dir.exists():
        return leaks
    for sf in sorted(src_dir.rglob("*")):
        if not sf.is_file() or sf.suffix.lower() not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        text = sf.read_text(encoding="utf-8", errors="ignore")
        if DOMAIN_LEAK_RE.search(text):
            leaks.append(sf.relative_to(src_dir).as_posix())
    return leaks


def check_packages(catalog_path: Path, log_path: Path) -> tuple[bool, list[str]]:
    messages: list[str] = []
    all_ok = True
    if not log_path.exists():
        messages.append(f"[FAIL] Missing upstream log: {log_path}")
        all_ok = False
    policies = load_policies(catalog_path)
    for pol in policies:
        pkg_name = str(pol.get("package", ""))
        expected_ver = str(pol.get("version", ""))
        local_dir = Path(str(pol.get("local_path", "")))
        pj_path = local_dir / "package.json"
        if not local_dir.exists() or not pj_path.exists():
            messages.append(f"[FAIL] {pkg_name}: missing directory/package.json at {local_dir}")
            all_ok = False
            continue
        pj = json.loads(pj_path.read_text(encoding="utf-8"))
        actual_ver = str(pj.get("version", ""))
        if expected_ver and actual_ver != expected_ver:
            messages.append(f"[FAIL] {pkg_name}: version mismatch (expected={expected_ver}, actual={actual_ver})")
            all_ok = False
            continue
        if not (local_dir / "dist").exists():
            messages.append(f"[FAIL] {pkg_name}: missing built dist/ directory")
            all_ok = False
            continue
        leaks = check_domain_leaks(local_dir / "src")
        if leaks:
            messages.append(f"[FAIL] {pkg_name}: domain leak detected in {leaks[:5]}")
            all_ok = False
            continue
        messages.append(f"[PASS] {pkg_name}@{actual_ver} (dist OK, 0 domain leaks)")
    return all_ok, messages


def pack_packages(catalog_path: Path, dest_dir: Path) -> tuple[bool, list[str]]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    npm_bin = shutil.which("npm")
    if not npm_bin:
        return False, ["[FAIL] npm not found in PATH"]
    messages: list[str] = []
    all_ok = True
    for pol in load_policies(catalog_path):
        pkg_name = str(pol.get("package", ""))
        local_dir = Path(str(pol.get("local_path", "")))
        cmd = [npm_bin, "pack", "--pack-destination", str(dest_dir)]
        proc = subprocess.run(cmd, cwd=str(local_dir), capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            messages.append(f"[FAIL] {pkg_name}: npm pack failed: {proc.stderr.strip()}")
            all_ok = False
        else:
            tarball = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else "unknown.tgz"
            messages.append(f"[PASS] {pkg_name}: packed -> {tarball}")
    return all_ok, messages


def main(argv: list[str] | None = None) -> int:
    ws = resolve_workspace_root()
    parser = argparse.ArgumentParser(description="Craftelist @incodiy/* package validator & packer")
    parser.add_argument("--catalog", default=str(ws / ".agents" / "workspace" / "REUSE_CATALOG.json"))
    parser.add_argument("--log", default=str(ws / ".agents" / "workspace" / "UPSTREAM_PACKAGE_LOG.md"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--pack", action="store_true")
    parser.add_argument("--dest", default=None)
    args = parser.parse_args(argv)

    ok = True
    if args.check:
        passed, msgs = check_packages(Path(args.catalog), Path(args.log))
        for m in msgs:
            print(m)
        ok = ok and passed
    if args.pack:
        if not args.dest:
            print("[FAIL] --dest is required with --pack")
            return 1
        passed, msgs = pack_packages(Path(args.catalog), Path(args.dest))
        for m in msgs:
            print(m)
        ok = ok and passed
    if not (args.check or args.pack):
        parser.print_help()
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
