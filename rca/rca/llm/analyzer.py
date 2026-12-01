"""Análisis de un incidente con el LLM: contexto → generación → validación → registro.

Una llamada a :func:`analyze` ejecuta ``repetitions`` análisis independientes con la
misma entrada (RF13) y devuelve un :class:`~rca.models.AnalysisRun` por repetición,
con todo lo necesario para auditar y repetir la evaluación: entrada exacta, salida
bruta, validación, tokens y duración.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from ..models import AnalysisRun, LLMUsage, Timeline, Validation
from .prompt import PROMPT_VERSION, SYSTEM_PROMPT, build_user_prompt, estimate_tokens, prompt_sha256
from .providers import LLMProvider, LLMRequest, ProviderError, ProviderRefusal
from .schema import build_output_schema
from .validator import validate


class ContextTooLargeError(ValueError):
    pass


def build_request(timeline: Timeline, architecture: dict, max_output_tokens: int,
                  max_input_tokens: int | None = None) -> LLMRequest:
    components = list(architecture["services"])
    user = build_user_prompt(timeline, architecture)
    if max_input_tokens and estimate_tokens(SYSTEM_PROMPT + user) > max_input_tokens:
        raise ContextTooLargeError(
            f"El contexto estimado ({estimate_tokens(SYSTEM_PROMPT + user)} tokens) supera MAX_INPUT_TOKENS "
            f"({max_input_tokens}); reduzca MAX_TIMELINE_EVENTS.")
    return LLMRequest(system=SYSTEM_PROMPT, user=user, json_schema=build_output_schema(components),
                      max_output_tokens=max_output_tokens)


def analyze_once(timeline: Timeline, provider: LLMProvider, request: LLMRequest, components: list[str],
                 repetition: int) -> AnalysisRun:
    text, stop_reason, served_model, error = None, None, None, None
    usage = LLMUsage(duration_s=0.0)
    parsed = None
    try:
        response = provider.generate(request)
        text, stop_reason, served_model = response.text, response.stop_reason, response.served_model
        usage = LLMUsage(input_tokens=response.input_tokens, output_tokens=response.output_tokens,
                         duration_s=round(response.duration_s, 3))
        validation, parsed = validate(text, timeline, components)
    except ProviderRefusal as exc:
        error, validation = str(exc), Validation(status="refused", issues=[str(exc)])
    except ProviderError as exc:
        error, validation = str(exc), Validation(status="provider_error", issues=[str(exc)])

    return AnalysisRun(
        run_id=uuid.uuid4().hex[:12],
        incident_id=timeline.incident_id,
        repetition=repetition,
        created_at=datetime.now(UTC),
        provider=provider.name,
        model=provider.model,
        served_model=served_model,
        prompt_version=PROMPT_VERSION,
        prompt_sha256=prompt_sha256(request.system, request.user, request.json_schema),
        system_prompt=request.system,
        user_prompt=request.user,
        output_schema=request.json_schema,
        provider_params=provider.params(),
        raw_output=text,
        stop_reason=stop_reason,
        parsed_output=parsed,
        validation=validation,
        usage=usage,
        timeline_stats=timeline.stats,
        error=error,
    )


def analyze(timeline: Timeline, provider: LLMProvider, architecture: dict, *, repetitions: int = 1,
            max_output_tokens: int = 16_000, max_input_tokens: int | None = None) -> list[AnalysisRun]:
    request = build_request(timeline, architecture, max_output_tokens, max_input_tokens)
    components = list(architecture["services"])
    return [analyze_once(timeline, provider, request, components, k) for k in range(1, repetitions + 1)]
