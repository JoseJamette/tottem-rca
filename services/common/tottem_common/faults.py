"""Inyección de fallos en caliente (escenarios E2 y pruebas).

El estado se modifica mediante ``POST /admin/fault`` sin reiniciar el pod, para que
la inyección no genere eventos de Kubernetes que contaminen el escenario. Por la
misma razón, ni el endpoint ni sus cambios de estado se registran en los logs de
aplicación: la causa real solo queda en el registro de incidentes del experimento.
"""

from __future__ import annotations

import asyncio
import os
import random
import time
from dataclasses import dataclass, field

from pydantic import BaseModel, Field


class FaultSpec(BaseModel):
    delay_ms: int = Field(0, ge=0, le=60_000, description="Retardo añadido a cada petición")
    error_rate: float = Field(0.0, ge=0.0, le=1.0, description="Probabilidad de responder 500")
    duration_s: float | None = Field(None, gt=0, description="Si se indica, el fallo se desactiva solo")


@dataclass
class FaultState:
    delay_ms: int = int(os.getenv("FAULT_DELAY_MS", "0"))
    error_rate: float = float(os.getenv("FAULT_ERROR_RATE", "0"))
    expires_at: float | None = None
    _rng: random.Random = field(default_factory=random.Random)

    def set(self, spec: FaultSpec) -> None:
        self.delay_ms = spec.delay_ms
        self.error_rate = spec.error_rate
        self.expires_at = time.monotonic() + spec.duration_s if spec.duration_s else None

    def _expire(self) -> None:
        if self.expires_at is not None and time.monotonic() >= self.expires_at:
            self.delay_ms, self.error_rate, self.expires_at = 0, 0.0, None

    async def apply_delay(self) -> None:
        self._expire()
        if self.delay_ms:
            await asyncio.sleep(self.delay_ms / 1000)

    def should_fail(self) -> bool:
        self._expire()
        return self.error_rate > 0 and self._rng.random() < self.error_rate

    def snapshot(self) -> dict:
        self._expire()
        return {"delay_ms": self.delay_ms, "error_rate": self.error_rate, "expires_at": self.expires_at}
