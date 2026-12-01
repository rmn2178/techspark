# Security Policy & Threat Model

## Scope & Assets

Floodline is a public, signed-out disaster assessment web application deployed on Google Cloud Run. Key assets protected by this design:

1. **Credentials & API Keys:** `GEMINI_API_KEY` (stored in environment or Google Cloud Secret Manager; never exposed to clients or git).
2. **Decision Integrity:** Resource assignments, routes, and priority scores must remain deterministic and immune to prompt injection in untrusted map/facility/video metadata.
3. **Service Availability:** Protection against oversized payloads, runaway concurrent video pipelines, and abusive request rates.
4. **Supply Chain & Runtime Surface:** Pinned dependencies, SHA-256 verified model weights, and a managed Google Cloud Run Buildpacks Python runtime with `/healthz` probes.

## Threat Matrix (SEC-1 through SEC-13)

| ID | Threat | Mitigation | Implementation File | Verification Test / Check |
|----|--------|------------|---------------------|---------------------------|
| **SEC-1** | Secret leakage in repo or git history | Secrets loaded only from env or Secret Manager; `.env` gitignored; `.env.example` uses placeholders; Gitleaks full-history scan in CI | `backend/app/core/config.py`, `.env.example`, `.github/workflows/ci.yml` | `scripts/check_repo_hygiene.sh`, CI `gitleaks` job |
| **SEC-2** | API key leaked to browser bundle | Gemini called strictly server-side in `llm.py`; frontend never receives or embeds keys | `backend/app/agents/llm.py`, `backend/app/main.py` | `backend/tests/security/test_headers.py` |
| **SEC-3** | Input tampering, mass assignment, path traversal | Pydantic models use `extra="forbid"` and explicit bounds; `run_id` validated by strict regex; file serving restricted to safe allowlisted paths | `backend/app/api/schemas.py`, `backend/app/api/routes_exports.py` | `backend/tests/security/test_paths.py`, `backend/tests/security/test_limits.py` |
| **SEC-4** | Abuse, DoS, event-loop starvation | Per-client sliding-window rate limit (`RATE_LIMIT_PER_MIN`), body-size cap (`MAX_BODY_BYTES`), concurrency semaphore (`MAX_CONCURRENT_RUNS`), 429 with `Retry-After`, outbound timeouts | `backend/app/api/limits.py`, `backend/app/api/security.py` | `backend/tests/security/test_limits.py` |
| **SEC-5** | XSS, clickjacking, MIME sniffing | Strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, `HSTS`, `COOP`/`CORP` | `backend/app/api/security.py` | `backend/tests/security/test_headers.py` |
| **SEC-6** | Wildcard CORS credential/data exposure | Same-origin FastAPI static mount; no `Access-Control-Allow-Origin: *` | `backend/app/main.py` | `backend/tests/security/test_headers.py` |
| **SEC-7** | Stack-trace or secret leakage in errors/logs | Central exception handler returns `{error:{code,message,request_id}}`; JSON logger redacts secret patterns | `backend/app/core/errors.py`, `backend/app/core/logging.py` | `backend/tests/security/test_headers.py`, `backend/tests/unit/core/` |
| **SEC-8** | Prompt injection via untrusted OSM/facility names or metadata | Untrusted strings delimited as inert data; Gemini output JSON-schema validated and never executed or rendered as raw HTML; deterministic core makes all decisions; `Verifier` checks every number and constraint | `backend/app/agents/llm.py`, `backend/app/agents/verifier.py`, `backend/app/agents/prompts/` | `backend/tests/security/test_injection.py` |
| **SEC-9** | Arbitrary code execution / tampered weights | Zero `eval`/`exec`/`pickle` on untrusted data; ONNX weights loaded only after SHA-256 verification against `models/checksums.txt` | `scripts/fetch_model.py`, `backend/app/perception/detectors/onnx_detector.py` | `backend/tests/unit/perception/` |
| **SEC-10** | Server-Side Request Forgery (SSRF) | No user-supplied URLs accepted anywhere in the API; outbound traffic limited to configured Google API endpoints | `backend/app/api/schemas.py`, `backend/app/agents/llm.py` | `backend/tests/security/test_paths.py` |
| **SEC-11** | Vulnerable dependencies or unsafe Python idioms | Pinned `requirements.txt`, `bandit -r backend/app -ll`, `Dependabot`, and weekly Dependabot updates | `requirements.txt`, `.github/workflows/ci.yml`, `.github/dependabot.yml` | CI `security` job |
| **SEC-12** | Runtime privilege escalation / bloated deployment surface | Google Cloud Run managed Buildpacks runtime (non-root execution, pinned `requirements.txt`, minimal `Procfile` entrypoint, no dev dependencies in production) with `/healthz` startup and liveness probes | `Procfile`, `deploy/service.yaml`, `deploy/cloudrun.sh` | `make build`, `backend/tests/integration/test_api_and_pipeline.py` |
| **SEC-13** | Undocumented threat model | Threat -> mitigation -> file -> test mapping maintained in this document | `SECURITY.md` | `scripts/check_readme.py` |

## Dependency & Vulnerability Policy

- Runtime and dev dependencies are pinned in `requirements.txt` and `requirements-dev.txt`.
- `.github/dependabot.yml` checks `pip`, `npm`, and `github-actions` weekly.
- CI runs `bandit`, `Dependabot`, and `gitleaks` on every push and pull request to `main`.

## Reporting Issues

For security vulnerabilities, open a private security advisory on GitHub rather than a public issue, and avoid including active credentials in reports.

## Known Gaps (Honest Disclosure)

- In-memory rate limiting (`backend/app/api/limits.py`) is per-instance; under multi-replica Cloud Run scale-out, Cloud Armor or a shared store would be needed for global rate enforcement.
- Authentication is intentionally omitted for the public signed-out demo mission; a production emergency operations centre deployment would require Identity-Aware Proxy (IAP) or OIDC authentication.
