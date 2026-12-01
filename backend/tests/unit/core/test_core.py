"""Unit tests for core config, Secret Manager, log redaction, and FastAPI security middleware."""

from __future__ import annotations

import logging
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.agents.llm import NoKeyLLMClient
from backend.app.agents.orchestrator import MissionOrchestrator
from backend.app.api.security import STRICT_CSP
from backend.app.core.config import Settings
from backend.app.core.logging import CloudJsonFormatter, redact_mapping, redact_text
from backend.app.main import create_app


class _FakeSecretStore:
    def __init__(self, secret_value: str | None = None, *, should_fail: bool = False) -> None:
        self._val = secret_value
        self._fail = should_fail
        self.calls: list[tuple[str, str]] = []

    def get_secret(self, project_id: str, secret_name: str) -> str | None:
        self.calls.append((project_id, secret_name))
        if self._fail:
            raise RuntimeError("Secret Manager unavailable")
        return self._val


class TestCoreAndSecurity(unittest.TestCase):
    def test_secret_manager_loading_and_failure_fallback(self) -> None:
        store = _FakeSecretStore(secret_value="AIzaSyFakeSecretValue1234567890")
        env = {
            "GEMINI_API_KEY": "",
            "GCP_PROJECT_ID": "floodline-proj",
            "GEMINI_SECRET_NAME": "gemini-api-key",
        }
        with patch.dict(os.environ, env, clear=False):
            settings = Settings(secret_store=store)
            self.assertTrue(settings.has_gemini_key)
            self.assertEqual(store.calls, [("floodline-proj", "gemini-api-key")])

        failing_store = _FakeSecretStore(should_fail=True)
        with patch.dict(os.environ, env, clear=False):
            settings_fail = Settings(secret_store=failing_store)
            self.assertFalse(settings_fail.has_gemini_key)

    def test_log_redaction_strips_keys_and_secrets(self) -> None:
        raw = "Calling Gemini with AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz1234 and api_key=supersecret"
        cleaned = redact_text(raw)
        self.assertNotIn("AIzaSy", cleaned)
        self.assertNotIn("supersecret", cleaned)
        self.assertIn("[REDACTED]", cleaned)

        mapped = redact_mapping({"gemini_api_key": "secret123", "model": "gemini-2.5-flash"})
        self.assertEqual(mapped["gemini_api_key"], "[REDACTED]")
        self.assertEqual(mapped["model"], "gemini-2.5-flash")

        formatter = CloudJsonFormatter()
        rec = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="api_key=leakme123",
            args=(),
            exc_info=None,
        )
        formatted = formatter.format(rec)
        self.assertNotIn("leakme123", formatted)
        self.assertIn("[REDACTED]", formatted)

    def test_api_security_headers_limits_and_range_streaming(self) -> None:
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "",
                "RATE_LIMIT_PER_MIN": "50",
                "MAX_BODY_BYTES": "2048",
                "FRAME_STRIDE": "5",
            },
            clear=False,
        ):
            cfg = Settings()
            orch = MissionOrchestrator(settings=cfg, llm_client=NoKeyLLMClient())
            app = create_app(settings=cfg, orchestrator=orch)
            client = TestClient(app)

            # 1. Health check + security headers
            r_health = client.get("/healthz")
            self.assertEqual(r_health.status_code, 200)
            self.assertEqual(r_health.headers.get("content-security-policy"), STRICT_CSP)
            self.assertEqual(r_health.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(r_health.headers.get("cross-origin-opener-policy"), "same-origin")
            self.assertEqual(r_health.headers.get("cross-origin-resource-policy"), "same-origin")
            self.assertIn("x-request-id", r_health.headers)

            # 2. Invalid run_id rejected with 422 envelope (no stack trace)
            r_bad_id = client.get("/api/v1/runs/../../etc/passwd")
            self.assertIn(r_bad_id.status_code, (404, 422))
            r_bad_id2 = client.get("/api/v1/runs/NOT_VALID_HEX")
            self.assertEqual(r_bad_id2.status_code, 422)
            self.assertIn("error", r_bad_id2.json())

            # 3. Path traversal on schema endpoint blocked
            r_schema_bad = client.get("/api/v1/schemas/..%2Fgeojson.py")
            self.assertEqual(r_schema_bad.status_code, 404)
            r_schema_ok = client.get("/api/v1/schemas/detections.schema.json")
            self.assertEqual(r_schema_ok.status_code, 200)

            # 4. Oversized body returns 413
            big_payload = "x" * 3000
            r_big = client.post(
                "/api/v1/runs",
                content=big_payload,
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(r_big.status_code, 413)
            self.assertEqual(r_big.json()["error"]["code"], "PAYLOAD_TOO_LARGE")

            # 5. Extra field forbidden (extra='forbid')
            r_extra = client.post("/api/v1/runs", json={"unknown_param": 123})
            self.assertEqual(r_extra.status_code, 422)

            # 6. Start run + Range video streaming + exports + SITREP
            r_run = client.post("/api/v1/runs", json={"frame_stride": 5})
            self.assertEqual(r_run.status_code, 200)
            run_id = r_run.json()["run_id"]

            r_range = client.get(
                f"/api/v1/runs/{run_id}/video.mp4", headers={"Range": "bytes=0-1023"}
            )
            self.assertEqual(r_range.status_code, 206)
            self.assertEqual(len(r_range.content), 1024)
            self.assertTrue(r_range.headers["content-range"].startswith("bytes 0-1023/"))

            r_vtt = client.get(f"/api/v1/runs/{run_id}/captions.vtt")
            self.assertEqual(r_vtt.status_code, 200)
            self.assertTrue(r_vtt.text.startswith("WEBVTT"))

            r_sitrep = client.get(f"/sitrep?run_id={run_id}")
            self.assertEqual(r_sitrep.status_code, 200)
            self.assertIn("Floodline Situation Report", r_sitrep.text)

    def test_rate_limiter_returns_429_with_retry_after(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "", "RATE_LIMIT_PER_MIN": "2"},
            clear=False,
        ):
            cfg = Settings()
            orch = MissionOrchestrator(settings=cfg, llm_client=NoKeyLLMClient())
            app = create_app(settings=cfg, orchestrator=orch)
            client = TestClient(app)

            self.assertEqual(client.get("/api/v1/mission").status_code, 200)
            self.assertEqual(client.get("/api/v1/mission").status_code, 200)
            r3 = client.get("/api/v1/mission")
            self.assertEqual(r3.status_code, 429)
            self.assertIn("retry-after", r3.headers)
            self.assertEqual(r3.json()["error"]["code"], "RATE_LIMIT_EXCEEDED")


if __name__ == "__main__":
    unittest.main()
