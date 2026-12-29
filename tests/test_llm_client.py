"""GemmaClient sends thinking off by default (thinking models were too slow for the timeout)."""

import httpx

from app.ai.llm_client import GemmaClient


def sent_body(monkeypatch) -> dict:
    seen: dict = {}

    def fake_post(url, json, headers, timeout):
        seen.update(json)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}}]}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(httpx, "post", fake_post)
    assert (
        GemmaClient(base_url="http://x/v1", model="m").complete([{"role": "user", "content": "hi"}]) == "ok"
    )
    return seen


def test_thinking_is_off_by_default(monkeypatch) -> None:
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    assert sent_body(monkeypatch)["reasoning_effort"] == "none"


def test_empty_setting_sends_nothing(monkeypatch) -> None:
    monkeypatch.setenv("LLM_REASONING_EFFORT", "")
    assert "reasoning_effort" not in sent_body(monkeypatch)
