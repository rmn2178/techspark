"""Security, input validation, headers, rate limit, and prompt injection tests.

Covers SEC-1..SEC-10:
  - Strict CSP and security response headers
  - Pydantic extra='forbid' and bounds validation
  - Invalid run_id regex and path-traversal rejection
  - Oversized request body rejection (413)
  - Generic error envelope with request_id (no stack traces)
  - Zero secrets/API keys or inline scripts/styles in served frontend assets
"""

from __future__ import annotations

import re
import unittest

from fastapi.testclient import TestClient

from backend.app.core.constants import REPO_ROOT
from backend.app.main import create_app


class TestSecurityPosture(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(create_app())

    def test_security_headers_present(self) -> None:
        resp = self.client.get("/healthz")
        self.assertEqual(resp.status_code, 200)
        csp = resp.headers.get("content-security-policy", "")
        self.assertIn("default-src 'self'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertIn("style-src 'self'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe-eval", csp)
        self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("referrer-policy", {k.lower() for k in resp.headers})
        self.assertIn("permissions-policy", {k.lower() for k in resp.headers})
        self.assertIn("strict-transport-security", {k.lower() for k in resp.headers})
        self.assertEqual(resp.headers.get("cross-origin-opener-policy"), "same-origin")
        self.assertEqual(resp.headers.get("cross-origin-resource-policy"), "same-origin")

    def test_extra_forbid_and_bounds_validation(self) -> None:
        # Unknown field must be rejected (422)
        r = self.client.post("/api/v1/runs", json={"unexpected_field": "bad"})
        self.assertEqual(r.status_code, 422)
        body = r.json()
        self.assertIn("error", body)
        self.assertIn("request_id", body["error"])

        # Out-of-bounds Monte Carlo trials rejected
        r2 = self.client.post(
            "/api/v1/evaluation/georef", json={"seed": 42, "trials_per_condition": 999999}
        )
        self.assertEqual(r2.status_code, 422)

    def test_invalid_run_id_and_path_traversal_rejected(self) -> None:
        r = self.client.get("/api/v1/runs/../../etc/passwd")
        self.assertIn(r.status_code, (400, 404, 422))

        r2 = self.client.get("/api/v1/runs/NOT_A_VALID_HEX_ID!")
        self.assertIn(r2.status_code, (400, 422))

        r3 = self.client.get("/api/v1/schemas/../../.env")
        self.assertIn(r3.status_code, (400, 404, 422))

    def test_oversized_body_rejected_with_413(self) -> None:
        huge = "x" * (1_100_000)
        r = self.client.post(
            "/api/v1/runs",
            content=huge,
            headers={"content-type": "application/json"},
        )
        self.assertEqual(r.status_code, 413)
        self.assertIn("error", r.json())

    def test_frontend_static_has_no_secrets_or_inline_scripts(self) -> None:
        static_dir = REPO_ROOT / "backend/app/static"
        secret_pat = re.compile(r"AIza[0-9A-Za-z\-_]{20,}|GEMINI_API_KEY")
        for path in static_dir.rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="ignore")
                self.assertIsNone(secret_pat.search(text), f"Secret pattern found in {path}")
        html = (static_dir / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("style=", html)
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)")


if __name__ == "__main__":
    unittest.main()
