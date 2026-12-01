import json

from conftest import synthetic

from rca.llm.validator import validate


def output(**overrides):
    data = {
        "hipotesis": [
            {"rango": 1, "componente": "inventory", "tipo_fallo": "latency", "descripcion": "a",
             "evidencias": ["ev-01"]},
            {"rango": 2, "componente": "orders", "tipo_fallo": "latency", "descripcion": "b", "evidencias": ["ev-02"]},
            {"rango": 3, "componente": "gateway", "tipo_fallo": "other", "descripcion": "c", "evidencias": ["ev-03"]},
        ],
        "explicacion": "texto",
        "sintomas_secundarios": ["ev-02"],
        "confianza": "media",
    }
    data.update(overrides)
    return json.dumps(data)


def test_grounded(components):
    validation, parsed = validate(output(), synthetic("E2")[2], components)
    assert validation.status == "grounded" and parsed["confianza"] == "media"
    assert validation.cited_ids == ["ev-01", "ev-02", "ev-03"]


def test_citing_nonexistent_event_is_ungrounded(components):
    # Ejemplo del plan de pruebas: una respuesta que cita un evento inexistente
    validation, _ = validate(output(sintomas_secundarios=["ev-999"]), synthetic("E2")[2], components)
    assert validation.status == "ungrounded" and validation.missing_ids == ["ev-999"]


def test_unknown_component_is_ungrounded():
    validation, _ = validate(output(), synthetic("E2")[2], ["gateway", "orders"])
    assert validation.status == "ungrounded"
    assert any("inventory" in i for i in validation.issues)


def test_invalid_json_and_schema(components):
    timeline = synthetic("E2")[2]
    assert validate("no es json", timeline, components)[0].status == "invalid_schema"
    two = json.loads(output())
    two["hipotesis"] = two["hipotesis"][:2]
    assert validate(json.dumps(two), timeline, components)[0].status == "invalid_schema"
    bad_type = json.loads(output())
    bad_type["hipotesis"][0]["tipo_fallo"] = "network"
    assert validate(json.dumps(bad_type), timeline, components)[0].status == "invalid_schema"
    no_evidence = json.loads(output())
    no_evidence["hipotesis"][0]["evidencias"] = []
    assert validate(json.dumps(no_evidence), timeline, components)[0].status == "invalid_schema"
    dup_rank = json.loads(output())
    dup_rank["hipotesis"][1]["rango"] = 1
    assert validate(json.dumps(dup_rank), timeline, components)[0].status == "invalid_schema"
