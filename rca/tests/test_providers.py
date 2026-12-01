"""Proveedores probados sin red: cliente de Anthropic simulado y transporte HTTP falso."""

import json
from types import SimpleNamespace

import httpx
import pytest

from rca.llm.providers import LLMRequest, ProviderError, ProviderRefusal
from rca.llm.providers.anthropic_provider import AnthropicProvider
from rca.llm.providers.ollama_provider import OllamaProvider
from rca.llm.providers.openai_compat_provider import OpenAICompatProvider
from rca.llm.providers.replay_provider import ReplayProvider

REQUEST = LLMRequest(system="sys", user="usr", json_schema={"type": "object"}, max_output_tokens=1000)


def fake_message(stop_reason="end_turn", text='{"ok": true}'):
    return SimpleNamespace(
        id="msg_1", model="claude-sonnet-5-5", stop_reason=stop_reason,
        stop_details=SimpleNamespace(category="cyber") if stop_reason == "refusal" else None,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1234, output_tokens=321))


def anthropic_with(monkeypatch, message):
    provider = AnthropicProvider("sk-test", "claude-sonnet-5-5", "medium", 30)
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        return message

    monkeypatch.setattr(provider._client.messages, "create", create)
    return provider, calls


def test_anthropic_uses_structured_output_and_no_sampling_params(monkeypatch):
    provider, calls = anthropic_with(monkeypatch, fake_message())
    response = provider.generate(REQUEST)
    [kwargs] = calls
    assert kwargs["model"] == "claude-sonnet-5-5" and kwargs["system"] == "sys"
    assert kwargs["output_config"] == {
        "effort": "medium", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert "temperature" not in kwargs  # rechazado por los modelos actuales
    assert response.text == '{"ok": true}' and (response.input_tokens, response.output_tokens) == (1234, 321)


def test_anthropic_refusal(monkeypatch):
    provider, _ = anthropic_with(monkeypatch, fake_message(stop_reason="refusal", text=""))
    with pytest.raises(ProviderRefusal):
        provider.generate(REQUEST)


def test_anthropic_requires_key():
    with pytest.raises(ProviderError):
        AnthropicProvider(None, "claude-sonnet-5-5", "medium", 30)


def patch_httpx_post(monkeypatch, handler):
    def post(url, json=None, headers=None, timeout=None):
        request = httpx.Request("POST", url, json=json, headers=headers)
        return httpx.Response(**handler(url, json, headers), request=request)

    monkeypatch.setattr(httpx, "post", post)


def test_ollama_sends_schema_and_deterministic_options(monkeypatch):
    seen = {}

    def handler(url, body, headers):
        seen.update(url=url, body=body)
        return {"status_code": 200, "json": {"model": "qwen3:8b", "message": {"content": '{"a": 1}'},
                                              "prompt_eval_count": 900, "eval_count": 200, "done_reason": "stop"}}

    patch_httpx_post(monkeypatch, handler)
    response = OllamaProvider("http://localhost:11434/", "qwen3:8b", 16384, 42, 30).generate(REQUEST)
    assert seen["url"] == "http://localhost:11434/api/chat"
    assert seen["body"]["format"] == {"type": "object"} and seen["body"]["stream"] is False
    assert seen["body"]["options"]["temperature"] == 0 and seen["body"]["options"]["num_ctx"] == 16384
    assert seen["body"]["options"]["num_predict"] == 1000 and seen["body"]["think"] is False
    assert response.text == '{"a": 1}' and response.input_tokens == 900


def test_openai_compat(monkeypatch):
    seen = {}

    def handler(url, body, headers):
        seen.update(url=url, body=body, headers=headers)
        return {"status_code": 200, "json": {"model": "m", "choices": [
            {"message": {"content": '{"b": 2}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5}}}

    patch_httpx_post(monkeypatch, handler)
    response = OpenAICompatProvider("http://localhost:8080/v1", "m", "k", 42, 30).generate(REQUEST)
    assert seen["url"] == "http://localhost:8080/v1/chat/completions"
    assert seen["body"]["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert seen["headers"]["Authorization"] == "Bearer k"
    assert response.text == '{"b": 2}' and response.output_tokens == 5


def test_http_errors_become_provider_errors(monkeypatch):
    patch_httpx_post(monkeypatch, lambda *a: {"status_code": 500, "text": "boom"})
    with pytest.raises(ProviderError):
        OllamaProvider("http://x", "m", 1, 1, 1).generate(REQUEST)


def test_replay_cycles(tmp_path):
    path = tmp_path / "r.json"
    path.write_text(json.dumps([{"x": 1}, "texto libre"]))
    provider = ReplayProvider(path)
    assert [provider.generate(REQUEST).text for _ in range(3)] == ['{"x": 1}', "texto libre", '{"x": 1}']
