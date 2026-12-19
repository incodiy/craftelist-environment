#!/usr/bin/env python3
"""Unit and smoke tests for Craftelist OpenAPI & @incodiy/* sync scripts and CI workflows."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

ENV_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = ENV_ROOT.parent
sys.path.insert(0, str(ENV_ROOT / "scripts"))

import check_ports  # noqa: E402
import sync_incodiy_packages as incodiy_sync  # noqa: E402
import sync_openapi_clients as openapi_sync  # noqa: E402


class SyncScriptsTests(unittest.TestCase):
    def test_openapi_spec_parity_happy_path(self) -> None:
        ssot = WORKSPACE_ROOT / ".agents" / "artifacts" / "craftelist" / "G1-ARCH" / "openapi.yaml"
        backend = WORKSPACE_ROOT / "craftelist-backend-api" / "openapi.yaml"
        ok, msg = openapi_sync.check_spec_parity(ssot, backend)
        self.assertTrue(ok, msg)

    def test_openapi_spec_parity_sad_path_detects_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / "a.yaml"
            b = Path(tmp) / "b.yaml"
            a.write_text("openapi: 3.1.0\n", encoding="utf-8")
            b.write_text("openapi: 3.1.1\n", encoding="utf-8")
            ok, msg = openapi_sync.check_spec_parity(a, b)
            self.assertFalse(ok)
            self.assertIn("drift", msg.lower())

    def test_openapi_implemented_routes_happy_path(self) -> None:
        yaml_p = WORKSPACE_ROOT / "craftelist-backend-api" / "openapi.yaml"
        rs_p = WORKSPACE_ROOT / "craftelist-backend-api" / "src" / "routes" / "openapi.rs"
        routes_dir = WORKSPACE_ROOT / "craftelist-backend-api" / "src" / "routes"
        ok, msg = openapi_sync.check_implemented_routes(yaml_p, rs_p, routes_dir)
        self.assertTrue(ok, msg)

    def test_openapi_implemented_routes_sad_path_missing_route(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            yaml_p = t / "openapi.yaml"
            rs_p = t / "openapi.rs"
            routes_dir = t / "routes"
            routes_dir.mkdir()
            yaml_p.write_text("openapi: 3.1.0\npaths:\n  /health/live:\n    get:\n", encoding="utf-8")
            rs_p.write_text("paths(\n    health::live,\n),\ncomponents(\n)", encoding="utf-8")
            (routes_dir / "ghost.rs").write_text('#[utoipa::path(get, path = "/ghost/endpoint")]\n', encoding="utf-8")
            ok, msg = openapi_sync.check_implemented_routes(yaml_p, rs_p, routes_dir)
            self.assertFalse(ok)
            self.assertIn("/ghost/endpoint", msg)

    def test_incodiy_packages_check_happy_path(self) -> None:
        catalog = WORKSPACE_ROOT / ".agents" / "workspace" / "REUSE_CATALOG.json"
        log_path = WORKSPACE_ROOT / ".agents" / "workspace" / "UPSTREAM_PACKAGE_LOG.md"
        ok, msgs = incodiy_sync.check_packages(catalog, log_path)
        self.assertTrue(ok, "\n".join(msgs))
        self.assertEqual(len(msgs), 7)

    def test_incodiy_packages_sad_path_domain_leak_and_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            pkg_dir = t / "fake-pkg"
            (pkg_dir / "src").mkdir(parents=True)
            (pkg_dir / "dist").mkdir()
            (pkg_dir / "package.json").write_text(json.dumps({"name": "@incodiy/fake", "version": "1.0.0"}), encoding="utf-8")
            (pkg_dir / "src" / "index.ts").write_text("export const brand = 'craftelist';\n", encoding="utf-8")
            catalog = t / "REUSE_CATALOG.json"
            catalog.write_text(
                json.dumps({
                    "package_policies": [
                        {"package": "@incodiy/fake", "version": "1.0.0", "local_path": str(pkg_dir)},
                        {"package": "@incodiy/missing", "version": "1.0.0", "local_path": str(t / "nope")},
                    ]
                }),
                encoding="utf-8",
            )
            log_path = t / "UPSTREAM_PACKAGE_LOG.md"
            log_path.write_text("# log\n", encoding="utf-8")
            ok, msgs = incodiy_sync.check_packages(catalog, log_path)
            self.assertFalse(ok)
            joined = "\n".join(msgs).lower()
            self.assertIn("domain leak", joined)
            self.assertIn("missing directory", joined)

    def test_ci_workflows_exist_and_have_no_live_secrets(self) -> None:
        workflows = [
            WORKSPACE_ROOT / "craftelist-core" / ".github" / "workflows" / "ci.yml",
            WORKSPACE_ROOT / "craftelist-backend-api" / ".github" / "workflows" / "ci.yml",
            WORKSPACE_ROOT / "craftelist-environment" / ".github" / "workflows" / "ci.yml",
        ]
        for wf in workflows:
            self.assertTrue(wf.exists(), f"Missing CI workflow: {wf}")
            content = wf.read_text(encoding="utf-8")
            self.assertIn("jobs:", content)
            self.assertNotIn("sk_live_", content)
            self.assertNotIn("xnd_production_", content)

    def test_check_ports_parses_and_detects_duplicates(self) -> None:
        sample = (
            "# comment\n"
            "HOST_API_PORT=8180\n"
            "HOST_PLATFORM_ADMIN_PORT=3101\n"
            "HOST_TENANT_ADMIN_PORT=3101\n"
            "JWT_SECRET=ignored\n"
        )
        parsed = check_ports.parse_host_ports(sample)
        self.assertEqual(parsed["HOST_API_PORT"], 8180)
        self.assertEqual(len(parsed), 3)
        dups = check_ports.find_duplicate_ports(parsed)
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0][0], 3101)


if __name__ == "__main__":
    unittest.main()
