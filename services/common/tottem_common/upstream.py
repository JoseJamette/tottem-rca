"""Cliente HTTP entre servicios con timeout y reintentos con espera exponencial.

La política (timeout de 2 s y hasta dos reintentos) es la descrita en 4.2.2. Se
mantiene a propósito porque es la que amplifica los fallos en cascada: cada
intento fallido produce un evento de log y multiplica la carga sobre el servicio
degradado.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from typing import Any

import httpx

from .context import correlation_id_var
from .logging import JsonLogger


class UpstreamError(Exception):
    """Fallo definitivo tras agotar los reintentos."""

    def __init__(self, upstream: str, error_type: str, status_code: int):
        super().__init__(f"{upstream}: {error_type}")
        self.upstream = upstream
        self.error_type = error_type
        self.status_code = status_code


class UpstreamClient:
    def __init__(self, logger: JsonLogger, *, timeout_s: float | None = None,
                 max_retries: int | None = None, backoff_base_s: float | None = None):
        self.logger = logger
        self.timeout_s = timeout_s if timeout_s is not None else float(os.getenv("UPSTREAM_TIMEOUT_S", "2.0"))
        self.max_retries = max_retries if max_retries is not None else int(os.getenv("UPSTREAM_MAX_RETRIES", "2"))
        self.backoff_base_s = backoff_base_s if backoff_base_s is not None else float(
            os.getenv("UPSTREAM_BACKOFF_BASE_S", "0.1"))
        self._client = httpx.AsyncClient(timeout=self.timeout_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(self, upstream: str, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Invoca ``url`` propagando ``X-Correlation-ID``; reintenta timeouts, conexiones rechazadas y 5xx."""
        attempts = self.max_retries + 1
        correlation_id = correlation_id_var.get()
        last_error, last_status = "none", 502
        for attempt in range(1, attempts + 1):
            request_id = f"r-{uuid.uuid4().hex[:10]}"
            headers = {"X-Correlation-ID": correlation_id or "", "X-Request-ID": request_id}
            started = time.perf_counter()
            try:
                response = await self._client.request(method, url, headers=headers, **kwargs)
                elapsed_ms = (time.perf_counter() - started) * 1000
                if response.status_code < 500:
                    self.logger.debug(
                        f"Call to {upstream} {url_path(url)} succeeded (attempt {attempt}/{attempts})",
                        kind="upstream_call", correlation_id=correlation_id, request_id=request_id,
                        status_code=response.status_code, response_time_ms=elapsed_ms, upstream=upstream)
                    return response
                last_error, last_status = "http_5xx", response.status_code
                message = f"HTTP {response.status_code} from {upstream} {url_path(url)} (attempt {attempt}/{attempts})"
            except httpx.TimeoutException:
                elapsed_ms = (time.perf_counter() - started) * 1000
                last_error, last_status = "timeout", 504
                message = f"Timeout calling {upstream} {url_path(url)} (attempt {attempt}/{attempts})"
            except httpx.ConnectError:
                elapsed_ms = (time.perf_counter() - started) * 1000
                last_error, last_status = "connection_refused", 503
                message = f"Connection refused calling {upstream} {url_path(url)} (attempt {attempt}/{attempts})"

            self.logger.error(message, kind="upstream_call", correlation_id=correlation_id,
                              request_id=request_id, status_code=last_status,
                              response_time_ms=elapsed_ms, error_type=last_error, upstream=upstream)
            if attempt < attempts:
                await asyncio.sleep(self.backoff_base_s * (2 ** (attempt - 1)))
        raise UpstreamError(upstream, last_error, last_status)


def url_path(url: str) -> str:
    return httpx.URL(url).path
