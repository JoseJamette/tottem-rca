"""Esquema de la respuesta del LLM (contrato C5).

El mismo esquema se usa de dos formas:

1. como restricción de decodificación enviada al proveedor (``build_output_schema``),
   de modo que el modelo solo pueda producir JSON con esta forma;
2. como modelo Pydantic (``RCAOutput``) con el que el validador comprueba la
   respuesta recibida, también cuando el proveedor garantiza el esquema.

El esquema enviado se limita a construcciones que todos los proveedores admiten
(objetos, listas, cadenas, enteros y ``enum`` de cadenas). Las restricciones de
cardinalidad (exactamente tres hipótesis, rangos 1–3, al menos una evidencia) se
comprueban en el validador.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..models import FAULT_TYPES

OUTPUT_SCHEMA_VERSION = "1"
CONFIDENCE_LEVELS = ("alta", "media", "baja")
N_HYPOTHESES = 3


def build_output_schema(components: list[str]) -> dict:
    """Esquema JSON de la respuesta; ``components`` es el vocabulario cerrado de servicios."""
    return {
        "type": "object",
        "properties": {
            "hipotesis": {
                "type": "array",
                "description": "Exactamente tres hipótesis de causa raíz, ordenadas por rango (1 = más probable).",
                "items": {
                    "type": "object",
                    "properties": {
                        "rango": {"type": "integer", "description": "1, 2 o 3"},
                        "componente": {"type": "string", "enum": list(components)},
                        "tipo_fallo": {"type": "string", "enum": list(FAULT_TYPES)},
                        "descripcion": {"type": "string", "description": "Una frase que resume la hipótesis."},
                        "evidencias": {
                            "type": "array",
                            "description": "Identificadores ev-NN de la línea temporal que sustentan la hipótesis.",
                            "items": {"type": "string"},
                        },
                    },
                    "required": ["rango", "componente", "tipo_fallo", "descripcion", "evidencias"],
                    "additionalProperties": False,
                },
            },
            "explicacion": {"type": "string", "description": "Explicación breve en español de la hipótesis 1."},
            "sintomas_secundarios": {
                "type": "array",
                "description": "Identificadores ev-NN que son consecuencia del fallo y no su causa.",
                "items": {"type": "string"},
            },
            "confianza": {"type": "string", "enum": list(CONFIDENCE_LEVELS)},
        },
        "required": ["hipotesis", "explicacion", "sintomas_secundarios", "confianza"],
        "additionalProperties": False,
    }


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rango: int = Field(..., ge=1, le=N_HYPOTHESES)
    componente: str
    tipo_fallo: Literal["crash", "latency", "capacity", "other"]
    descripcion: str
    evidencias: list[str] = Field(..., min_length=1)


class RCAOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hipotesis: list[Hypothesis] = Field(..., min_length=N_HYPOTHESES, max_length=N_HYPOTHESES)
    explicacion: str = Field(..., min_length=1)
    sintomas_secundarios: list[str]
    confianza: Literal["alta", "media", "baja"]
