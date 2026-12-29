"""Thin async LLM client for brief narration.

Speaks two wire formats over plain ``httpx``: Anthropic's Messages API and the
OpenAI chat-completions format, which local and free-tier servers (Ollama, Groq,
Gemini, OpenRouter) accept. One bounded call per brief. When narration is off
this module is never used, so the app and its tests run offline with no key.
"""

from __future__ import annotations

from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger("praxis.brief.llm")


class LlmError(RuntimeError):
    """Raised when the LLM call fails or returns an unusable response."""


def _is_transient(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code == 429 or exc.response.status_code >= 500
    return isinstance(exc, httpx.TransportError)


class LlmClient:
    """Single-turn completions from the configured provider."""

    def __init__(self, settings: Settings) -> None:
        if not settings.llm_ready:
            raise LlmError("LLM narration is not configured")
        self._settings = settings
        self._base_url = settings.llm_base_url.rstrip("/")

    def _request(self, system: str, user: str) -> tuple[str, dict[str, str], dict[str, Any]]:
        s = self._settings
        body: dict[str, Any] = {"model": s.llm_model, "max_tokens": s.llm_max_tokens}
        if s.llm_provider == "anthropic":
            headers = {"x-api-key": s.llm_api_key or "", "anthropic-version": s.llm_api_version}
            body |= {"system": system, "messages": [{"role": "user", "content": user}]}
            return f"{self._base_url}/v1/messages", headers, body
        headers = {"authorization": f"Bearer {s.llm_api_key}"} if s.llm_api_key else {}
        body["messages"] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        return f"{self._base_url}/chat/completions", headers, body

    async def complete(self, system: str, user: str) -> str:
        """Return the text of one completion, retrying transient failures."""
        url, headers, body = self._request(system, user)

        @retry(
            reraise=True,
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=0.5, max=4),
            retry=retry_if_exception(_is_transient),
        )
        async def call() -> dict[str, Any]:
            async with httpx.AsyncClient(timeout=self._settings.llm_timeout_s) as client:
                response = await client.post(url, headers=headers, json=body)
                response.raise_for_status()
                return response.json()

        try:
            text = _extract_text(await call())
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            log.warning("brief.llm_call_failed", error=str(exc))
            raise LlmError(str(exc)) from exc
        if not text.strip():
            raise LlmError("LLM returned an empty completion")
        return text


def _extract_text(data: dict[str, Any]) -> str:
    """Completion text from either wire format."""
    if "choices" in data:
        return data["choices"][0]["message"]["content"] or ""
    return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
