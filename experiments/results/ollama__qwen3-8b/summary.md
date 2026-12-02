# Resultados — ollama__qwen3-8b

Recuentos y proporciones por escenario (sin contrastes estadísticos; ver apartado 3.3.4).

| Escenario | Top-1 comp. | Top-1 comp.+tipo | Top-3 | Fundamentadas en la causa | Esquema válido | Estables | Línea base B comp. | Línea base B comp.+tipo |
|---|---|---|---|---|---|---|---|---|
| E1 | 25/25 (100 %) | 25/25 (100 %) | 25/25 (100 %) | 25/25 (100 %) | 25/25 (100 %) | 5/5 (100 %) | 5/5 (100 %) | 5/5 (100 %) |
| E2 | 10/25 (40 %) | 10/25 (40 %) | 25/25 (100 %) | 24/25 (96 %) | 25/25 (100 %) | 5/5 (100 %) | 0/5 (0 %) | 0/5 (0 %) |
| E3 | 16/25 (64 %) | 0/25 (0 %) | 16/25 (64 %) | 16/25 (64 %) | 16/25 (64 %) | 3/5 (60 %) | 1/5 (20 %) | 0/5 (0 %) |
| Total | 51/75 (68 %) | 35/75 (47 %) | 66/75 (88 %) | 65/75 (87 %) | 66/75 (88 %) | 13/15 (87 %) | 6/15 (40 %) | 5/15 (33 %) |

## Coste

| Escenario | Eventos en bruto (media) | Eventos en línea temporal (media) | Reducción % (media) | Tokens entrada (media) | Tokens salida (media) | Segundos (media) |
|---|---|---|---|---|---|---|
| E1 | 27583.4 | 67.0 | 99.8 | 4995.6 | 1189.1 | 73.3 |
| E2 | 34197.2 | 40.8 | 99.9 | 3442.0 | 776.1 | 65.3 |
| E3 | 56144.4 | 90.0 | 99.8 | 6776.4 | 1509.9 | 152.0 |
| Total | 39308.3 | 65.9 | 99.8 | 5071.3 | 1158.4 | 96.9 |

## Estado de validación

- grounded: 65
- invalid_schema: 9
- ungrounded: 1
