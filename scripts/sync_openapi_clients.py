#!/usr/bin/env python3
"""OpenAPI contract parity, route drift check, and TypeScript client codegen helper."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys


def resolve_workspace_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_spec_parity(ssot: Path, backend: Path, sync: bool = False) -> tuple[bool, str]:
    if not ssot.exists():
        return False, f"SSOT OpenAPI spec missing: {ssot}"
    if sync:
        backend.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ssot, backend)
    if not backend.exists():
        return False, f"Backend OpenAPI spec missing: {backend}"
    h_ssot = sha256_file(ssot)
    h_back = sha256_file(backend)
    if h_ssot != h_back:
        return False, f"OpenAPI SHA-256 drift detected (ssot={h_ssot[:12]} != backend={h_back[:12]})"
    return True, f"OpenAPI parity OK (sha256={h_ssot[:12]})"


def extract_utoipa_paths(openapi_rs: Path) -> list[str]:
    text = openapi_rs.read_text(encoding="utf-8")
    m = re.search(r"paths\s*\((.*?)\)\s*,\s*components", text, re.DOTALL)
    if not m:
        return []
    return [line.strip().rstrip(",") for line in m.group(1).splitlines() if line.strip() and not line.strip().startswith("//")]


def extract_route_annotations(routes_dir: Path) -> set[str]:
    found: set[str] = set()
    path_re = re.compile(r'path\s*=\s*"([^"]+)"')
    for rs in sorted(routes_dir.glob("*.rs")):
        if rs.name in ("mod.rs", "openapi.rs"):
            continue
        text = rs.read_text(encoding="utf-8")
        for m in path_re.finditer(text):
            found.add(m.group(1))
    return found


INTERNAL_PROBE_PATHS = {"/health/live", "/health/ready"}


def normalize_api_path(path: str) -> str:
    return path[len("/api/v1"):] if path.startswith("/api/v1/") else path


def check_implemented_routes(openapi_yaml: Path, openapi_rs: Path, routes_dir: Path) -> tuple[bool, str]:
    if not openapi_yaml.exists() or not openapi_rs.exists():
        return False, "Missing openapi.yaml or openapi.rs"
    spec_text = openapi_yaml.read_text(encoding="utf-8")
    yaml_paths = set(re.findall(r"^  (/[^:\s]+):\s*$", spec_text, re.MULTILINE))
    registered = extract_utoipa_paths(openapi_rs)
    annotated = extract_route_annotations(routes_dir)
    if not registered:
        return False, "No utoipa paths found in openapi.rs"
    missing = sorted(
        p for p in annotated
        if p not in INTERNAL_PROBE_PATHS
        and p not in yaml_paths
        and normalize_api_path(p) not in yaml_paths
    )
    if missing:
        return False, f"Undocumented routes missing from openapi.yaml: {missing}"
    return True, f"Route check OK (registered={len(registered)}, annotated={len(annotated)}, yaml_paths={len(yaml_paths)})"


def generate_ts_client(spec: Path, out_file: Path) -> tuple[bool, str]:
    if not spec.exists():
        return False, f"OpenAPI spec not found: {spec}"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    npx_bin = shutil.which("npx")
    if not npx_bin:
        return False, "npx not found in PATH"
    cmd = [npx_bin, "--yes", "openapi-typescript", str(spec), "-o", str(out_file)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return False, f"openapi-typescript failed: {proc.stderr.strip() or proc.stdout.strip()}"
    if not out_file.exists() or out_file.stat().st_size == 0:
        return False, f"Generated TypeScript file is empty: {out_file}"
    return True, f"Generated TS client: {out_file} ({out_file.stat().st_size} bytes)"


def main(argv: list[str] | None = None) -> int:
    ws = resolve_workspace_root()
    parser = argparse.ArgumentParser(description="Craftelist OpenAPI parity & codegen helper")
    parser.add_argument("--ssot", default=str(ws / ".agents" / "artifacts" / "craftelist" / "G1-ARCH" / "openapi.yaml"))
    parser.add_argument("--backend-spec", default=str(ws / "craftelist-backend-api" / "openapi.yaml"))
    parser.add_argument("--openapi-rs", default=str(ws / "craftelist-backend-api" / "src" / "routes" / "openapi.rs"))
    parser.add_argument("--routes-dir", default=str(ws / "craftelist-backend-api" / "src" / "routes"))
    parser.add_argument("--check-spec", action="store_true")
    parser.add_argument("--sync-spec", action="store_true")
    parser.add_argument("--check-implemented", action="store_true")
    parser.add_argument("--generate-ts", action="store_true")
    parser.add_argument("--out-file", default=None)
    args = parser.parse_args(argv)

    ok = True
    if args.sync_spec or args.check_spec:
        passed, msg = check_spec_parity(Path(args.ssot), Path(args.backend_spec), sync=args.sync_spec)
        print(("[PASS] " if passed else "[FAIL] ") + msg)
        ok = ok and passed
    if args.check_implemented:
        passed, msg = check_implemented_routes(Path(args.backend_spec), Path(args.openapi_rs), Path(args.routes_dir))
        print(("[PASS] " if passed else "[FAIL] ") + msg)
        ok = ok and passed
    if args.generate_ts:
        if not args.out_file:
            print("[FAIL] --out-file is required with --generate-ts")
            return 1
        passed, msg = generate_ts_client(Path(args.backend_spec), Path(args.out_file))
        print(("[PASS] " if passed else "[FAIL] ") + msg)
        ok = ok and passed
    if not (args.sync_spec or args.check_spec or args.check_implemented or args.generate_ts):
        parser.print_help()
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
