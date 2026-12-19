#!/usr/bin/env python3
"""
Pre-flight host TCP port conflict checker for Craftelist Docker stacks.
Reads all HOST_*_PORT entries from craftelist-environment/.env (never prints secrets).
"""

from __future__ import annotations

import socket
import sys
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def parse_host_ports(env_text: str) -> dict[str, int]:
    ports: dict[str, int] = {}
    for raw in env_text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if key.startswith("HOST_") and key.endswith("_PORT"):
            ports[key] = int(val.strip())
    return ports


def is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def find_duplicate_ports(ports: dict[str, int]) -> list[tuple[int, list[str]]]:
    by_port: dict[int, list[str]] = {}
    for name, port in ports.items():
        by_port.setdefault(port, []).append(name)
    return [(p, names) for p, names in by_port.items() if len(names) > 1]


def main() -> int:
    if not ENV_PATH.exists():
        print(f"ERROR: {ENV_PATH} not found. Copy .env.example to .env first.")
        return 1
    ports = parse_host_ports(ENV_PATH.read_text(encoding="utf-8"))
    if not ports:
        print("ERROR: No HOST_*_PORT entries found in .env.")
        return 1
    dups = find_duplicate_ports(ports)
    if dups:
        for port, names in dups:
            print(f"CONFLICT: duplicate port {port} assigned to {names}")
        return 1
    print(f"PORT_CHECK OK — {len(ports)} HOST_*_PORT entries unique:")
    for key, port in sorted(ports.items()):
        state = "IN_USE" if is_port_in_use(port) else "FREE"
        print(f"  - {key}={port} ({state})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
