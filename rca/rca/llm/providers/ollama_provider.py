"""Proveedor local con Ollama (API nativa ``/api/chat``).

Ollama aplica decodificación restringida por el esquema JSON pasado en ``format``.
Se fijan ``temperature = 0`` y una semilla para maximizar la repetibilidad, y
``num_ctx`` para que la línea temporal completa quepa en el contexto (el valor por
defecto de Ollama es pequeño y truncaría la entrada sin avisar).
"""

from __future__ import annotations

import time

import httpx

from .base import LLMRequest, LLMResponse, ProviderError


class OllamaProvider:
    name = "ollama"

    def __init__(self, base_url: str, model: str, num_ctx: int, seed: int, timeout_s: float):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx
        self.seed = seed
        self.timeout_s = timeout_s

    def params(self) -> dict:
        return {"model": self.model, "temperature": 0, "seed": self.seed, "num_ctx": self.num_ctx}

    def generate(self, request: LLMRequest) -> LLMResponse:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": request.system},
                         {"role": "user", "content": request.user}],
            "format": request.json_schema,
            "stream": False,
            "options": {"temperature": 0, "seed": self.seed, "num_ctx": self.num_ctx,
                        "num_predict": request.max_output_tokens},
        }
        started = time.perf_counter()
        try:
            response = httpx.post(f"{self.base_url}/api/chat", json=body, timeout=self.timeout_s)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as exc:
            raise ProviderError(f"Error llamando a Ollama en {self.base_url}: {exc}") from exc
        return LLMResponse(
            text=data.get("message", {}).get("content", ""),
            input_tokens=data.get("prompt_eval_count"),
            output_tokens=data.get("eval_count"),
            duration_s=time.perf_counter() - started,
            stop_reason=data.get("done_reason"),
            served_model=data.get("model"),
        )
