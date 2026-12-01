"""Interfaz común de los proveedores de LLM.

El resto del motor solo conoce :class:`LLMProvider`; el proveedor concreto se elige
por configuración (``LLM_PROVIDER``). Cada implementación traduce la misma
:class:`LLMRequest` (instrucciones, mensaje y esquema JSON) a su API y devuelve una
:class:`LLMResponse` homogénea con el texto, los tokens y la duración.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class LLMRequest:
    system: str
    user: str
    json_schema: dict
    max_output_tokens: int


@dataclass
class LLMResponse:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    duration_s: float
    stop_reason: str | None = None
    served_model: str | None = None
    raw: dict = field(default_factory=dict)


class ProviderError(RuntimeError):
    """El proveedor no devolvió una respuesta usable (red, autenticación, límite, formato)."""


class ProviderRefusal(ProviderError):
    """El modelo rechazó la petición por sus políticas de seguridad."""


@runtime_checkable
class LLMProvider(Protocol):
    name: str
    model: str

    def params(self) -> dict:
        """Parámetros de generación que afectan a la reproducibilidad (se guardan en cada ejecución)."""
        ...

    def generate(self, request: LLMRequest) -> LLMResponse:
        ...
