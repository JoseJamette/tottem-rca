"""Fábrica de proveedores: elige la implementación según ``LLM_PROVIDER``."""

from __future__ import annotations

from ...config import Settings
from .base import LLMProvider, LLMRequest, LLMResponse, ProviderError, ProviderRefusal


def get_provider(settings: Settings, name: str | None = None) -> LLMProvider:
    name = name or settings.llm_provider
    secret = lambda s: s.get_secret_value() if s else None  # noqa: E731
    if name == "anthropic":
        from .anthropic_provider import AnthropicProvider
        return AnthropicProvider(secret(settings.anthropic_api_key), settings.anthropic_model,
                                 settings.anthropic_effort, settings.llm_timeout_s)
    if name == "ollama":
        from .ollama_provider import OllamaProvider
        return OllamaProvider(settings.ollama_base_url, settings.ollama_model, settings.ollama_num_ctx,
                              settings.llm_seed, settings.llm_timeout_s, num_predict=settings.ollama_num_predict,
                              think=settings.ollama_think)
    if name == "openai_compat":
        from .openai_compat_provider import OpenAICompatProvider
        return OpenAICompatProvider(settings.openai_compat_base_url, settings.openai_compat_model,
                                    secret(settings.openai_compat_api_key), settings.llm_seed, settings.llm_timeout_s)
    if name == "replay":
        from .replay_provider import ReplayProvider
        return ReplayProvider(settings.replay_file)
    raise ValueError(f"LLM_PROVIDER desconocido: {name}")


__all__ = ["LLMProvider", "LLMRequest", "LLMResponse", "ProviderError", "ProviderRefusal", "get_provider"]
