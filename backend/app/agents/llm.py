"""LLM client protocol and Gemini/degraded implementations with caching and retry isolation.

Inputs/Outputs:
- LLMClientProtocol.generate_json(system_prompt, user_prompt, max_output_tokens) -> LLMResult
- GeminiLLMClient: lazy google.genai.Client, transient-only retries, SHA-256 cache, token logs.
- NoKeyLLMClient: explicit degraded client triggering labelled template fallback.
Conventions: Never logs API keys; separates timeout/quota/auth/malformed_json errors.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Literal, Protocol

from backend.app.core.cache import BoundedCache
from backend.app.core.compat import StrictModel
from backend.app.core.constants import DEFAULT_GEMINI_TIMEOUT_S, MAX_LLM_RETRIES
from backend.app.core.logging import get_logger

logger = get_logger(__name__)

LLMMode = Literal["gemini", "template", "degraded"]
TRANSIENT_CATEGORIES = frozenset({"timeout", "service_error"})


class LLMResult(StrictModel):
    """Structured result of an LLM call with explicit mode and error classification."""

    ok: bool
    text: str = ""
    parsed_json: dict[str, Any] | None = None
    mode: LLMMode = "degraded"
    model: str = "none"
    error_category: str | None = None
    prompt_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False


class LLMClientProtocol(Protocol):
    """Protocol implemented by GeminiLLMClient, NoKeyLLMClient, and test fakes."""

    mode: str

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_output_tokens: int = 512,
    ) -> LLMResult:
        """Request strict JSON output from the language model."""
        ...


class NoKeyLLMClient:
    """Explicit degraded-mode client used when GEMINI_API_KEY is absent."""

    mode: str = "template"

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_output_tokens: int = 512,
    ) -> LLMResult:
        return LLMResult(
            ok=False,
            text="",
            parsed_json=None,
            mode="degraded",
            model="none",
            error_category="no_api_key",
        )


class GeminiLLMClient:
    """Google Gemini client via google-genai with caching, timeouts, and transient retries."""

    mode: str = "gemini"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-2.5-flash",
        timeout_s: float = DEFAULT_GEMINI_TIMEOUT_S,
        max_retries: int = MAX_LLM_RETRIES,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout_s = timeout_s
        self._max_retries = max(0, max_retries)
        self._client = client
        self._cache: BoundedCache[LLMResult] = BoundedCache(max_items=64)

    def _cache_key(self, system_prompt: str, user_prompt: str, max_output_tokens: int) -> str:
        raw = f"{self._model}|{max_output_tokens}|{system_prompt}|{user_prompt}".encode()
        return hashlib.sha256(raw).hexdigest()

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self._api_key.strip():
            raise _CategorizedLLMError("auth", "GEMINI_API_KEY is empty")
        try:
            from google import genai  # type: ignore[import-not-found]
        except ImportError as exc:
            raise _CategorizedLLMError("sdk_unavailable", "google-genai is not installed") from exc
        self._client = genai.Client(api_key=self._api_key)
        return self._client

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_output_tokens: int = 512,
    ) -> LLMResult:
        """Generate strict JSON with SHA-256 caching and transient-only retry."""
        cache_key = self._cache_key(system_prompt, user_prompt, max_output_tokens)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return LLMResult(
                ok=cached.ok,
                text=cached.text,
                parsed_json=cached.parsed_json,
                mode=cached.mode,
                model=cached.model,
                error_category=cached.error_category,
                prompt_tokens=cached.prompt_tokens,
                output_tokens=cached.output_tokens,
                cached=True,
            )

        last_category = "service_error"
        for attempt in range(self._max_retries + 1):
            try:
                client = self._get_client()
                raw_text, prompt_tok, out_tok = self._call_model(
                    client,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_output_tokens=max_output_tokens,
                )
                try:
                    parsed = json.loads(raw_text)
                except json.JSONDecodeError as exc:
                    raise _CategorizedLLMError(
                        "malformed_json", "Model returned invalid JSON"
                    ) from exc

                if not isinstance(parsed, dict):
                    raise _CategorizedLLMError("malformed_json", "Expected JSON object from model")

                logger.info(
                    "Gemini JSON generation succeeded",
                    extra={
                        "extra_fields": {
                            "model": self._model,
                            "prompt_tokens": prompt_tok,
                            "output_tokens": out_tok,
                        }
                    },
                )
                result = LLMResult(
                    ok=True,
                    text=raw_text,
                    parsed_json=parsed,
                    mode="gemini",
                    model=self._model,
                    prompt_tokens=prompt_tok,
                    output_tokens=out_tok,
                    cached=False,
                )
                self._cache.set(cache_key, result)
                return result
            except _CategorizedLLMError as exc:
                last_category = exc.category
                if exc.category not in TRANSIENT_CATEGORIES or attempt >= self._max_retries:
                    break
                time.sleep(0.05 * (attempt + 1))
            except TimeoutError:
                last_category = "timeout"
                if attempt >= self._max_retries:
                    break
                time.sleep(0.05 * (attempt + 1))
            except Exception as exc:  # noqa: BLE001
                last_category = _classify_llm_exception(exc)
                if last_category not in TRANSIENT_CATEGORIES or attempt >= self._max_retries:
                    break
                time.sleep(0.05 * (attempt + 1))

        logger.warning(
            "Gemini JSON generation degraded; falling back to template",
            extra={"extra_fields": {"model": self._model, "error_category": last_category}},
        )
        return LLMResult(
            ok=False,
            text="",
            parsed_json=None,
            mode="degraded",
            model=self._model,
            error_category=last_category,
        )

    def _call_model(
        self,
        client: Any,
        *,
        system_prompt: str,
        user_prompt: str,
        max_output_tokens: int,
    ) -> tuple[str, int, int]:
        if hasattr(client, "generate_json_text"):
            out = client.generate_json_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_output_tokens=max_output_tokens,
                timeout_s=self._timeout_s,
            )
            if isinstance(out, tuple):
                return str(out[0]), int(out[1]), int(out[2])
            return str(out), 0, 0

        from google.genai import types  # type: ignore[import-not-found]

        response = client.models.generate_content(
            model=self._model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                max_output_tokens=max_output_tokens,
                temperature=0.0,
            ),
        )
        text = str(getattr(response, "text", "") or "")
        usage = getattr(response, "usage_metadata", None)
        p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
        o_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
        return text, p_tok, o_tok


class _CategorizedLLMError(Exception):
    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category


def _classify_llm_exception(exc: Exception) -> str:
    msg = f"{type(exc).__name__}: {exc}".lower()
    if "timeout" in msg or "deadline" in msg:
        return "timeout"
    if "quota" in msg or "429" in msg or "resource_exhausted" in msg:
        return "quota"
    if "auth" in msg or "401" in msg or "403" in msg or "api key" in msg or "permission" in msg:
        return "auth"
    return "service_error"


def wrap_untrusted_data(label: str, text: str) -> str:
    """Safely delimit untrusted external text (OSM/facility/road names) before prompt inclusion."""
    sanitized = text.replace("</untrusted_data>", "[/untrusted_data]")
    return f'<untrusted_data label="{label}">{sanitized}</untrusted_data>'
