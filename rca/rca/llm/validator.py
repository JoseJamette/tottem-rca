"""Validación de la respuesta del LLM (RF11).

Se aplica sin reintentos ni correcciones manuales; el resultado se contabiliza tal
cual en la evaluación:

* ``invalid_schema``: no es JSON, o no cumple el esquema (tres hipótesis, rangos
  1–3 sin repetir, al menos una evidencia por hipótesis, campos obligatorios).
* ``ungrounded``: la forma es correcta pero algún componente no existe, o algún
  identificador citado (en evidencias o en síntomas secundarios) no está en la
  línea temporal. Es la señal de alucinación.
* ``grounded``: todo lo citado existe.
"""

from __future__ import annotations

import json

from pydantic import ValidationError

from ..models import Timeline, Validation
from .schema import RCAOutput


def parse_output(text: str) -> tuple[dict | None, list[str]]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, [f"JSON inválido: {exc.msg} (posición {exc.pos})"]
    if not isinstance(data, dict):
        return None, ["La respuesta no es un objeto JSON"]
    return data, []


def validate(text: str, timeline: Timeline, components: list[str]) -> tuple[Validation, dict | None]:
    """Devuelve la validación y la salida parseada (si es JSON)."""
    data, issues = parse_output(text)
    if data is None:
        return Validation(status="invalid_schema", issues=issues), None

    try:
        output = RCAOutput.model_validate(data)
    except ValidationError as exc:
        issues = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()]
        return Validation(status="invalid_schema", issues=issues), data

    ranks = sorted(h.rango for h in output.hipotesis)
    if ranks != [1, 2, 3]:
        return Validation(status="invalid_schema", issues=[f"Rangos no válidos: {ranks}"]), data

    known_ids = timeline.ids()
    cited: list[str] = []
    for h in output.hipotesis:
        if h.componente not in components:
            issues.append(f"Hipótesis {h.rango}: componente desconocido '{h.componente}'")
        cited.extend(h.evidencias)
    cited.extend(output.sintomas_secundarios)
    cited_unique = list(dict.fromkeys(cited))
    missing = [i for i in cited_unique if i not in known_ids]
    if missing:
        issues.append(f"Identificadores citados que no existen en la línea temporal: {', '.join(missing)}")

    status = "ungrounded" if issues else "grounded"
    return Validation(status=status, issues=issues, cited_ids=cited_unique, missing_ids=missing), data
