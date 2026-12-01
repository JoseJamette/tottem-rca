from datetime import UTC, datetime, timedelta
from functools import lru_cache

import pytest

from rca.config import Settings
from rca.llm.prompt import load_architecture
from rca.pipeline import correlate
from rca.synthetic import generate

T0 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=UTC)


def ts(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


@lru_cache
def synthetic(scenario: str):
    """Incidente sintético a 5 rps (rápido) y su línea temporal; se cachea entre pruebas."""
    incident, docs = generate(scenario, T0, rps=5.0, seed=11)
    return incident, docs, correlate(docs, incident)


@pytest.fixture
def architecture():
    return load_architecture(Settings().architecture_file)


@pytest.fixture
def components(architecture):
    return list(architecture["services"])
