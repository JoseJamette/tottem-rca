"""Construcción del contexto para el LLM (4.2.5). Versión del prompt: ``PROMPT_VERSION``.

La petición tiene tres partes:

1. **Instrucciones de sistema** (``SYSTEM_PROMPT``): papel de asistente de
   diagnóstico y reglas de respuesta.
2. **Arquitectura** estática (``architecture.yaml``): servicios, dependencias,
   política de timeouts y reintentos, HPA y forma de registrar los eventos.
3. **Línea temporal** del incidente en una tabla compacta, con tiempos relativos al
   instante de alerta t0.

El prompt no contiene el identificador del incidente, el nombre del escenario ni la
causa real. El texto se congela en el hito H6: cualquier cambio posterior exige
incrementar ``PROMPT_VERSION``.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from ..models import AggregatedEvent, Timeline

PROMPT_VERSION = "1.0"
MAX_MESSAGE_CHARS = 140

SYSTEM_PROMPT = """\
Eres un asistente de diagnóstico para ingenieros de operaciones (SRE) que atienden un incidente \
en una aplicación de microservicios desplegada sobre Kubernetes. Recibirás la arquitectura del \
sistema y la línea temporal de eventos de observabilidad (logs agregados y eventos del \
orquestador) alrededor del instante de la alerta. Tu tarea es proponer la causa raíz.

Reglas:
1. Distingue la causa raíz (el fallo inicial) de los síntomas secundarios que ese fallo provoca \
en otros componentes.
2. Razona con el orden temporal y con las dependencias entre servicios: un fallo se propaga hacia \
los servicios que invocan al componente afectado, no en sentido contrario. El campo "upstream" \
indica a qué servicio se estaba llamando cuando se produjo un error.
3. Los eventos del orquestador (pods, réplicas, autoescalado, sondas) pueden ser causa o reacción; \
justifica cuál de las dos son.
4. Propón exactamente tres hipótesis distintas, ordenadas por probabilidad (rango 1 = más probable).
5. Cada hipótesis debe citar en "evidencias" al menos un identificador de evento (ev-NN) que la \
sustente. Usa únicamente identificadores que aparezcan en la línea temporal; no inventes eventos.
6. "componente" debe ser uno de los servicios de la arquitectura. "tipo_fallo" debe ser: crash \
(caída o indisponibilidad del componente), latency (degradación del tiempo de respuesta), capacity \
(capacidad insuficiente o saturación por carga) u other (cualquier otro).
7. En "sintomas_secundarios" enumera los identificadores de los eventos que consideras \
consecuencia del fallo y no su causa.
8. "explicacion" justifica la hipótesis 1 en español, en 120 palabras como máximo, haciendo \
referencia a los eventos por su identificador.
9. "confianza" es alta, media o baja según lo concluyente que sea la evidencia.
"""

TABLE_HEADER = ("id | inicio_s | fin_s | servicio | origen | nivel | tipo | error | upstream | n | "
                "lat_ms min/media/max | http | mensaje")


def load_architecture(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def render_architecture(arch: dict) -> str:
    lines = []
    for name, svc in arch["services"].items():
        calls = ", ".join(svc.get("calls", [])) or "ninguno"
        lines.append(f"- {name}: {svc['role']} Invoca a: {calls}. Réplicas: {svc.get('replicas', '1')}."
                     + (f" {svc['notes']}" if svc.get("notes") else ""))
    p = arch["policies"]
    lines.append(f"- Llamadas entre servicios: timeout de {p['timeout_s']} s; {p['retries']}.")
    lines.append(f"- Registro: {' '.join(str(p['logging']).split())}")
    lines.append(f"- Plataforma: {arch['platform']}")
    return "\n".join(lines)


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.0f}"


def render_event(e: AggregatedEvent, t0) -> str:
    start = (e.first_ts - t0).total_seconds()
    end = (e.last_ts - t0).total_seconds()
    latency = "-" if e.latency_avg_ms is None else \
        f"{_fmt(e.latency_min_ms)}/{_fmt(e.latency_avg_ms)}/{_fmt(e.latency_max_ms)}"
    http = ",".join(str(c) for c in e.status_codes) or "-"
    message = " ".join(e.message.split())[:MAX_MESSAGE_CHARS]
    return " | ".join([e.id, f"{start:+.1f}", f"{end:+.1f}", e.service, e.source, e.level, e.event_type,
                       e.error_type, e.upstream or "-", str(e.count), latency, http, message])


def render_timeline(timeline: Timeline) -> str:
    rows = [TABLE_HEADER] + [render_event(e, timeline.t0) for e in timeline.events]
    return "\n".join(rows)


def build_user_prompt(timeline: Timeline, architecture: dict) -> str:
    s = timeline.stats
    before = (timeline.t0 - timeline.window_start).total_seconds()
    after = (timeline.window_end - timeline.t0).total_seconds()
    return f"""\
## Arquitectura
{render_architecture(architecture)}

## Incidente
Instante de la alerta (t0): {timeline.t0.isoformat()}
Ventana analizada: de t0−{before:.0f} s a t0+{after:.0f} s. Los tiempos de la tabla son segundos relativos a t0.
Los eventos repetidos están agregados: "n" es el número de eventos originales, "inicio_s" y "fin_s" el \
primero y el último. Las peticiones correctas con latencia normal se han omitido.

## Línea temporal ({s.in_timeline} eventos agregados a partir de {s.raw_events} eventos en bruto)
{render_timeline(timeline)}

Propón la causa raíz siguiendo las reglas y el formato de respuesta indicados."""


def prompt_sha256(system: str, user: str, schema: dict) -> str:
    import json

    payload = json.dumps({"system": system, "user": user, "schema": schema}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def estimate_tokens(text: str) -> int:
    """Estimación conservadora (≈ 3,5 caracteres por token) para el control del límite de contexto."""
    return int(len(text) / 3.5) + 1
