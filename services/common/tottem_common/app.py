"""Fábrica de aplicaciones FastAPI con la instrumentación común de los tres servicios.

Cada petición entrante (salvo ``/healthz`` y ``/admin/*``) produce exactamente un
evento de log al terminar:

* ``INFO``  petición correcta y rápida;
* ``WARN``  petición correcta pero más lenta que ``SLOW_REQUEST_MS`` (aviso de latencia);
* ``ERROR`` respuesta 5xx, con la clase de error que la provocó.

Si el servicio tiene un límite de concurrencia (``MAX_INFLIGHT`` > 0) y se supera,
la petición se rechaza con 503 y se registra un evento ``overload``.
"""

from __future__ import annotations

import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .context import correlation_id_var, request_id_var
from .faults import FaultSpec, FaultState
from .logging import JsonLogger
from .upstream import UpstreamClient, UpstreamError

UNLOGGED_PREFIXES = ("/healthz", "/admin")


def create_app(service_name: str, *, generates_correlation_id: bool = False) -> FastAPI:
    logger = JsonLogger(service_name)
    faults = FaultState()
    slow_ms = float(os.getenv("SLOW_REQUEST_MS", "1000"))
    max_inflight = int(os.getenv("MAX_INFLIGHT", "0"))
    inflight = 0

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.upstream = UpstreamClient(logger)
        logger.info(f"{service_name} started", kind="lifecycle")
        yield
        logger.info(f"{service_name} stopping", kind="lifecycle")
        await app.state.upstream.aclose()

    app = FastAPI(title=service_name, lifespan=lifespan)
    app.state.logger = logger
    app.state.faults = faults

    @app.middleware("http")
    async def instrument(request: Request, call_next):
        nonlocal inflight
        if request.url.path.startswith(UNLOGGED_PREFIXES):
            return await call_next(request)

        correlation_id = request.headers.get("X-Correlation-ID") or None
        if correlation_id is None and generates_correlation_id:
            correlation_id = uuid.uuid4().hex[:12]
        request_id = request.headers.get("X-Request-ID") or f"r-{uuid.uuid4().hex[:10]}"
        correlation_id_var.set(correlation_id)
        request_id_var.set(request_id)
        started = time.perf_counter()
        route = f"{request.method} {request.url.path}"

        if max_inflight and inflight >= max_inflight:
            logger.warning(f"Rejected {route}: {inflight} requests in flight (limit {max_inflight})",
                        kind="overload", correlation_id=correlation_id, request_id=request_id,
                        status_code=503, response_time_ms=0, error_type="overload")
            return JSONResponse({"error": "overload"}, status_code=503,
                                headers={"X-Correlation-ID": correlation_id or ""})

        inflight += 1
        try:
            await faults.apply_delay()
            if faults.should_fail():
                request.state.error_type = "http_5xx"
                response = JSONResponse({"error": "internal"}, status_code=500)
            else:
                response = await call_next(request)
        finally:
            inflight -= 1

        elapsed_ms = (time.perf_counter() - started) * 1000
        error_type = getattr(request.state, "error_type", "none")
        upstream = getattr(request.state, "upstream", None)
        common = dict(kind="request", correlation_id=correlation_id, request_id=request_id,
                      status_code=response.status_code, response_time_ms=elapsed_ms, upstream=upstream)
        if response.status_code >= 500:
            logger.error(f"{route} failed with {response.status_code} ({error_type})",
                         error_type=error_type if error_type != "none" else "http_5xx", **common)
        elif elapsed_ms > slow_ms:
            logger.warning(f"{route} completed slowly in {elapsed_ms:.0f} ms", **common)
        else:
            logger.info(f"{route} completed", **common)
        response.headers["X-Correlation-ID"] = correlation_id or ""
        return response

    @app.exception_handler(UpstreamError)
    async def upstream_failed(request: Request, exc: UpstreamError):
        request.state.error_type = exc.error_type
        request.state.upstream = exc.upstream
        return JSONResponse({"error": exc.error_type, "upstream": exc.upstream}, status_code=exc.status_code)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok", "service": service_name}

    @app.get("/admin/fault")
    async def get_fault():
        return faults.snapshot()

    @app.post("/admin/fault")
    async def set_fault(spec: FaultSpec):
        faults.set(spec)
        return faults.snapshot()

    return app
