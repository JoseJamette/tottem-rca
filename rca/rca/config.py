"""Configuración del motor, leída de variables de entorno o del fichero ``.env``.

Los secretos (``ANTHROPIC_API_KEY``, ``ES_PASSWORD``) solo existen aquí y en ``.env``;
nunca se copian a los registros de ejecución.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- Elasticsearch -------------------------------------------------------------
    es_url: str = "https://localhost:9200"
    es_user: str = "elastic"
    es_password: SecretStr | None = None
    es_ca_certs: str | None = None
    es_verify_certs: bool = True
    es_logs_index: str = "logs-app-*"
    es_events_index: str = "k8s-events-*"
    es_page_size: int = 2000

    # --- Motor de correlación (4.2.4) ---------------------------------------------
    window_before_s: int = 120
    window_after_s: int = 300
    burst_gap_s: float = Field(5.0, description="Hueco máximo entre eventos de una misma ráfaga")
    noise_percentile: float = 95.0
    max_timeline_events: int = 150
    max_input_tokens: int = 12_000

    # --- LLM (4.2.5) -----------------------------------------------------------------
    # Por defecto, modelo local sin coste (Ollama). Anthropic es opcional y requiere API key.
    llm_provider: Literal["anthropic", "ollama", "openai_compat", "replay"] = "ollama"
    llm_max_output_tokens: int = 16_000  # incluye el razonamiento interno del modelo
    llm_timeout_s: float = 600.0  # un modelo local en CPU puede tardar minutos
    llm_seed: int = 42

    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:8b"
    ollama_num_ctx: int = 16_384
    ollama_num_predict: int = 2048
    ollama_think: bool = False  # razonamiento previo del modelo: mejora el análisis pero multiplica el tiempo en CPU

    openai_compat_base_url: str = "http://localhost:8080/v1"
    openai_compat_model: str = "local-model"
    openai_compat_api_key: SecretStr | None = None

    replay_file: str | None = None

    # --- Rutas -----------------------------------------------------------------------
    experiments_dir: Path = REPO_ROOT / "experiments"
    architecture_file: Path = Path(__file__).resolve().parent / "architecture.yaml"

    @property
    def incidents_dir(self) -> Path:
        return self.experiments_dir / "incidents"

    @property
    def snapshots_dir(self) -> Path:
        return self.experiments_dir / "snapshots"

    @property
    def runs_dir(self) -> Path:
        return self.experiments_dir / "runs"

    @property
    def results_dir(self) -> Path:
        return self.experiments_dir / "results"


@lru_cache
def get_settings() -> Settings:
    return Settings()
