"""Proveedor de respuestas grabadas, para pruebas y demostraciones sin red (4.2.8).

``REPLAY_FILE`` apunta a un JSON que puede ser:

* un objeto con la respuesta (se devuelve siempre la misma), o
* una lista de respuestas, que se devuelven en orden cíclico. Cada elemento puede ser
  el objeto de respuesta o una cadena con el texto literal (útil para probar salidas
  que no son JSON válido).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .base import LLMRequest, LLMResponse, ProviderError


class ReplayProvider:
    name = "replay"

    def __init__(self, path: str | Path | None = None, responses: list | None = None, model: str = "replay"):
        if responses is None:
            if not path:
                raise ProviderError("Falta REPLAY_FILE para el proveedor replay")
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            responses = data if isinstance(data, list) else [data]
        self._responses = responses
        self._next = 0
        self.model = model

    def params(self) -> dict:
        return {"model": self.model, "responses": len(self._responses)}

    def generate(self, request: LLMRequest) -> LLMResponse:
        started = time.perf_counter()
        item = self._responses[self._next % len(self._responses)]
        self._next += 1
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return LLMResponse(text=text, input_tokens=None, output_tokens=None,
                           duration_s=time.perf_counter() - started, stop_reason="replay", served_model=self.model)
