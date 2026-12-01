"""Proveedor local genérico para servidores compatibles con la API de OpenAI.

Sirve para llama.cpp (``llama-server``), LM Studio, vLLM u Ollama en modo ``/v1``.
La restricción de formato se pide con ``response_format = json_schema``; su
cumplimiento depende del servidor, por eso el validador vuelve a comprobarlo.
"""

from __future__ import annotations

import time

import httpx

from .base import LLMRequest, LLMResponse, ProviderError


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(self, base_url: str, model: str, api_key: str | None, seed: int, timeout_s: float):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.seed = seed
        self.timeout_s = timeout_s

    def params(self) -> dict:
        return {"model": self.model, "temperature": 0, "seed": self.seed, "base_url": self.base_url}

    def generate(self, request: LLMRequest) -> LLMResponse:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": request.system},
                         {"role": "user", "content": request.user}],
            "temperature": 0,
            "seed": self.seed,
            "max_tokens": request.max_output_tokens,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "rca_result", "strict": True, "schema": request.json_schema}},
        }
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        started = time.perf_counter()
        try:
            response = httpx.post(f"{self.base_url}/chat/completions", json=body, headers=headers,
                                  timeout=self.timeout_s)
            response.raise_for_status()
            data = response.json()
            choice = data["choices"][0]
        except (httpx.HTTPError, KeyError, IndexError) as exc:
            raise ProviderError(f"Error llamando a {self.base_url}: {exc}") from exc
        usage = data.get("usage") or {}
        return LLMResponse(
            text=choice.get("message", {}).get("content") or "",
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            duration_s=time.perf_counter() - started,
            stop_reason=choice.get("finish_reason"),
            served_model=data.get("model"),
        )
