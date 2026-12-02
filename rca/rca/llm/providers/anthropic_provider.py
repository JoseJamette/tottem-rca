"""Proveedor Anthropic (por defecto ``claude-sonnet-5-5``) con salidas estructuradas.

``output_config.format`` restringe la respuesta al esquema JSON, de modo que el
primer bloque de texto es JSON conforme. Los modelos actuales no admiten fijar la
temperatura; la reproducibilidad se controla fijando el identificador del modelo y
el nivel de esfuerzo (``effort``), y el no determinismo se mide con repeticiones.

No se activan modelos de respaldo ante un rechazo: la evaluación exige que todas
las respuestas procedan del mismo modelo, así que un rechazo se registra como tal.
"""

from __future__ import annotations

import time

import anthropic

from .base import LLMRequest, LLMResponse, ProviderError, ProviderRefusal


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str | None, model: str, effort: str, timeout_s: float):
        if not api_key:
            raise ProviderError("Falta ANTHROPIC_API_KEY en .env")
        self.model = model
        self.effort = effort
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_s, max_retries=2)

    def params(self) -> dict:
        return {"model": self.model, "effort": self.effort, "thinking": "adaptive (por defecto)"}

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        try:
            message = self._client.messages.create(
                model=self.model,
                max_tokens=request.max_output_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.user}],
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": request.json_schema},
                },
            )
        except anthropic.RateLimitError as exc:
            raise ProviderError(f"Límite de peticiones de Anthropic: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Error {exc.status_code} de Anthropic: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError(f"No se pudo conectar con Anthropic: {exc}") from exc
        duration = time.perf_counter() - started

        if message.stop_reason == "refusal":
            category = getattr(message.stop_details, "category", None) if message.stop_details else None
            raise ProviderRefusal(f"El modelo rechazó la petición (categoría: {category})")
        text = next((block.text for block in message.content if block.type == "text"), "")
        return LLMResponse(
            text=text,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
            duration_s=duration,
            stop_reason=message.stop_reason,
            served_model=message.model,
            raw={"id": message.id},
        )
