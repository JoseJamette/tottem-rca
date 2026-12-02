"""Registro estructurado en JSON (contrato C1, tabla 9 de la memoria).

Cada evento se escribe como una línea JSON en la salida estándar. Filebeat la lee
del fichero del contenedor, la decodifica y añade los metadatos de Kubernetes.

Campos que escribe el servicio:

    @timestamp, service.name, pod.name, log.level, message, correlation_id,
    request_id, status_code, response_time_ms, error_type, upstream, kind,
    schema_version

`kind` clasifica el evento para el motor de correlación sin depender del
texto del mensaje: ``request`` (petición entrante terminada), ``upstream_call``
(intento de llamada saliente fallido), ``overload`` (petición rechazada por
saturación) o ``lifecycle`` (arranque y parada del proceso).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from datetime import UTC, datetime
from typing import Any

SCHEMA_VERSION = "1"

LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "ERROR": 40}

# Clases de error normalizadas (tabla 9). ``none`` indica ausencia de error.
ERROR_TYPES = ("timeout", "connection_refused", "http_5xx", "overload", "none")


class JsonLogger:
    """Logger mínimo, sin dependencias, que emite el esquema común de campos."""

    def __init__(self, service_name: str, pod_name: str | None = None, level: str | None = None):
        self.service_name = service_name
        self.pod_name = pod_name or os.getenv("POD_NAME", "local")
        self.min_level = LEVELS[(level or os.getenv("LOG_LEVEL", "INFO")).upper()]
        self._lock = threading.Lock()

    def log(
        self,
        level: str,
        message: str,
        *,
        kind: str,
        correlation_id: str | None = None,
        request_id: str | None = None,
        status_code: int | None = None,
        response_time_ms: float | None = None,
        error_type: str = "none",
        upstream: str | None = None,
        **extra: Any,
    ) -> None:
        if LEVELS[level] < self.min_level:
            return
        if error_type not in ERROR_TYPES:
            raise ValueError(f"error_type desconocido: {error_type}")
        record: dict[str, Any] = {
            "@timestamp": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "service.name": self.service_name,
            "pod.name": self.pod_name,
            "log.level": level,
            "message": message,
            "kind": kind,
            "correlation_id": correlation_id,
            "request_id": request_id,
            "status_code": status_code,
            "response_time_ms": None if response_time_ms is None else int(round(response_time_ms)),
            "error_type": error_type,
            "upstream": upstream,
            "schema_version": SCHEMA_VERSION,
        }
        record.update(extra)
        line = json.dumps({k: v for k, v in record.items() if v is not None}, ensure_ascii=False)
        with self._lock:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()

    def debug(self, message: str, **kw: Any) -> None:
        self.log("DEBUG", message, **kw)

    def info(self, message: str, **kw: Any) -> None:
        self.log("INFO", message, **kw)

    def warning(self, message: str, **kw: Any) -> None:
        self.log("WARN", message, **kw)

    def error(self, message: str, **kw: Any) -> None:
        self.log("ERROR", message, **kw)
