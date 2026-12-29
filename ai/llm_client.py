"""The only way to call the AI model (CLAUDE.md: "Never call the AI model except through
llm_client. Never log document text or prompts."). Gemma 4 on CTL's own servers, via an
OpenAI-compatible endpoint (docs/decisions/0003-ai-gemma4.md).

W0-05: complete(messages, schema=None) with timeouts, retries, JSON-schema validation, no
content logging. A FakeLLMClient is provided for tests so they never need a real model.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Protocol

import httpx


class LLMError(RuntimeError):
    pass


class LLMClient(Protocol):
    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any] | None = None) -> str: ...


class GemmaClient:
    """Calls LLM_BASE_URL (OpenAI-compatible /chat/completions). Config from env only —
    never hardcoded, per CLAUDE.md.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float = 60.0,
        max_retries: int = 2,
    ):
        try:
            self._base_url = (base_url or os.environ["LLM_BASE_URL"]).rstrip("/")
            self._model = model or os.environ["LLM_MODEL"]
        except KeyError as e:
            # Missing config is a service problem, not a crash — the router turns LLMError
            # into a plain 503, same as the model being unreachable.
            raise LLMError(f"Missing required environment variable: {e}") from e
        self._api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        # Thinking models (qwen3.5) spend 15s+ reasoning before a one-line answer, so long
        # board-paper prompts overran the timeout. "none" turns it off; set it empty to send nothing.
        self._reasoning_effort = os.environ.get("LLM_REASONING_EFFORT", "none")
        self._timeout = timeout
        self._max_retries = max_retries

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any] | None = None) -> str:
        body: dict[str, Any] = {"model": self._model, "messages": messages, "temperature": 0}
        if self._reasoning_effort:
            body["reasoning_effort"] = self._reasoning_effort
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": schema, "strict": True},
            }
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = httpx.post(
                    f"{self._base_url}/chat/completions",
                    json=body,
                    headers=headers,
                    timeout=self._timeout,
                )
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"] or ""
                if schema is not None:
                    json.loads(content)  # raises if the model didn't return valid JSON
                return content
            except (httpx.HTTPError, KeyError, json.JSONDecodeError) as e:
                last_error = e
                if attempt < self._max_retries:
                    time.sleep(2**attempt)
        # Never log messages/content here — only that the call failed (CLAUDE.md).
        raise LLMError(f"LLM call failed after {self._max_retries + 1} attempts") from last_error


class FakeLLMClient:
    """For tests — returns a fixed response, never reaches the network."""

    def __init__(self, response: str = "This is a test answer."):
        self.response = response
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]], schema: dict[str, Any] | None = None) -> str:
        self.calls.append(messages)
        return self.response


def get_llm_client(timeout: float = 60.0, max_retries: int = 2) -> LLMClient:
    return GemmaClient(timeout=timeout, max_retries=max_retries)
