from __future__ import annotations

import re
import unittest
from pathlib import Path

ENV_ROOT = Path(__file__).resolve().parent.parent


class TestInfraWave1Readiness(unittest.TestCase):
    def test_prod_compose_network_and_port_isolation(self) -> None:
        compose_path = ENV_ROOT / "docker-compose.prod.yml"
        self.assertTrue(compose_path.exists(), "docker-compose.prod.yml must exist")
        text = compose_path.read_text(encoding="utf-8")

        for required_svc in (
            "caddy:",
            "postgres:",
            "redis:",
            "craftelist-api-a:",
            "craftelist-api-b:",
            "craftelist-worker:",
            "platform-admin:",
            "tenant-admin:",
            "frontpage:",
            "backup-sidecar:",
            "craftelist_internal:",
        ):
            self.assertIn(required_svc, text)

        # Only caddy is allowed to publish host ports (80 & 443)
        ports_occurrences = re.findall(r"^\s+ports:\s*$", text, flags=re.MULTILINE)
        self.assertEqual(len(ports_occurrences), 1, "Only caddy may declare host ports:")
        self.assertIn('"80:80"', text)
        self.assertIn('"443:443"', text)

    def test_caddyfile_dns01_healthcheck_and_headers(self) -> None:
        caddyfile = (ENV_ROOT / "caddy" / "Caddyfile").read_text(encoding="utf-8")
        self.assertIn("dns cloudflare {env.CLOUDFLARE_API_TOKEN}", caddyfile)
        self.assertIn("health_uri /health/ready", caddyfile)
        self.assertIn("Strict-Transport-Security", caddyfile)
        self.assertIn("admin.{$APP_ROOT_DOMAIN}", caddyfile)
        self.assertIn("app.{$APP_ROOT_DOMAIN}", caddyfile)
        self.assertIn("api.{$APP_ROOT_DOMAIN}", caddyfile)
        self.assertIn("*.{$APP_ROOT_DOMAIN}", caddyfile)

    def test_postgres_pitr_walg_config(self) -> None:
        pitr_conf = (ENV_ROOT / "postgres" / "postgresql.pitr.conf").read_text(encoding="utf-8")
        self.assertIn("archive_mode = on", pitr_conf)
        self.assertIn("archive_timeout = 300", pitr_conf)
        self.assertIn("wal-g wal-push %p", pitr_conf)

    def test_env_prod_example_covers_all_required_compose_vars(self) -> None:
        compose_text = (ENV_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
        env_text = (ENV_ROOT / ".env.prod.example").read_text(encoding="utf-8")

        defined_keys = {
            line.split("=", 1)[0].strip()
            for line in env_text.splitlines()
            if line.strip() and not line.strip().startswith("#") and "=" in line
        }
        required_vars = set(re.findall(r"\$\{([A-Z0-9_]+):\?", compose_text))
        missing = required_vars - defined_keys
        self.assertEqual(missing, set(), f"Missing vars in .env.prod.example: {missing}")
        self.assertIn("APP_ENV=production", env_text)
        self.assertIn("ALLOW_DEV_SEED=false", env_text)


if __name__ == "__main__":
    unittest.main()
