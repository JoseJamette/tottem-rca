# Guion de demostración para la defensa

Demostración en vivo de unos **5 minutos**, sin clúster ni GPU: la interfaz trabaja con
los 15 incidentes reales y los 75 análisis guardados en `experiments/`. El clúster y
Ollama solo hacen falta para lanzar un análisis nuevo, que es opcional.

## Preparación (antes de entrar en la sala)

```bash
python3 -m venv .venv && . .venv/bin/activate
make install
make demo        # Streamlit en http://localhost:8501, con datos reales guardados
```

Abra en pestañas, en este orden, las vistas de la demo. Cada enlace fija el incidente,
la repetición y el modo, de modo que no hay que hacer clic en directo:

| # | Vista | URL |
|---|---|---|
| 1 | E1-01, caída de pod (caso fácil) | `http://localhost:8501/?incidente=E1-01&rep=1` |
| 2 | E2-02, latencia: el LLM acierta donde la línea base B falla | `http://localhost:8501/?incidente=E2-02&rep=1` |
| 3 | E2-02 en modo investigador (causa real y línea base B) | `http://localhost:8501/?incidente=E2-02&rep=1&investigador=1` |
| 4 | E3-01, capacidad: componente correcto, tipo de fallo incorrecto | `http://localhost:8501/?incidente=E3-01&rep=1&investigador=1` |
| 5 | E3-04, respuesta cortada (limitación) | `http://localhost:8501/?incidente=E3-04&rep=1&investigador=1` |

Plan B: si el portátil falla, las mismas vistas están capturadas en
[`docs/screens/demo/`](screens/demo/) (`make screens` las regenera) y en la presentación.

## Guion

1. **Contexto (30 s).** «Tres servicios encadenados en minikube; 20 peticiones/s; se
   inyecta un fallo con causa conocida.» Señale en la cabecera: *34 086 eventos en bruto
   → 34 en la línea temporal (99,9 %)*.
2. **E1-01 (45 s).** La hipótesis 1 es `inventory — Caída`, y los eventos de Kubernetes
   que eliminan el pod aparecen justo en t0. «Aquí cualquier regla acierta.»
3. **E2-02 (90 s).** Hipótesis 1 `inventory — Latencia`. Active *Mostrar solo las
   evidencias citadas*: los rombos marcan ev-17 y ev-18 en la línea temporal. Pase al modo
   investigador: la línea base B dice **gateway**, porque el primer error registrado es un
   timeout de gateway (+2,1 s) y la petición lenta de inventory se registra al terminar
   (+2,6 s). «El modelo razona con las dependencias; la regla, solo con el orden.»
4. **E3-01 (60 s).** El modelo señala **orders** (correcto) pero como *caída*: las sondas
   fallidas hacen que un servicio saturado parezca caído. Es la frontera crash/capacity
   que propone corregir el prompt v1.1.
5. **E3-04 (45 s).** «La respuesta no cumple el formato esperado»: el modelo enumera
   todas las evidencias y agota los 2 048 tokens. Es el problema mayor de la evaluación
   heurística (heurística 9) y 9 de las 75 respuestas.
6. **Cierre (30 s).** «Útil como lista corta de hipótesis con evidencias (top-3 del 88 %),
   no como diagnóstico automático.»

Opcional, con Ollama en marcha: pulse *Analizar ahora con ollama* en E2-02 (unos 45-60 s
con GPU). Si no hay GPU, no lo haga en directo.

## Órdenes de terminal útiles

```bash
rca correlate E2-02 --show            # línea temporal en texto (sin ES ni LLM)
rca prompt E2-02 --source saved       # prompt exacto enviado al modelo
cat experiments/results/ollama__qwen3-8b/summary.md
```

## Preguntas probables del tribunal

| Pregunta | Respuesta corta y dónde está la evidencia |
|---|---|
| ¿Por qué no un modelo comercial? | Coste cero, sin envío de datos y pesos fijados (digest). La interfaz de proveedores permite repetir con otro modelo sin cambiar el motor (`--provider`). Resultados = cota inferior. |
| ¿Por qué falla la línea base B en E2? | El log de una petición se escribe al terminar: la lenta (2,5 s) aparece después que los timeouts que provoca (memoria 4.2.4). |
| ¿Por qué el tipo en E3 es 0 %? | Sondas fallidas + conexiones rechazadas = indisponibilidad, que es la definición de *crash* del prompt. Prompt v1.1 la precisa. |
| ¿Es estable el modelo? | 13/15 incidentes con el mismo veredicto. Rep. 2-5 idénticas byte a byte (caché de prompt de Ollama). |
| ¿Alucina? | 1 respuesta de 75 con un identificador inexistente; el problema es la evidencia excesiva, no la inventada. |
| ¿Por qué 97 s si el objetivo era 60 s? | Hardware y longitud de salida; el motor de correlación tarda segundos. Las salidas cortadas tardan 190-240 s. |
| ¿Validez externa? | Un nodo y tres servicios; solo logs y eventos. Trabajo futuro: métricas, trazas, multinodo, Chaos Mesh. |
| ¿Usabilidad? | Evaluación heurística del autor (Nielsen): 0 catastróficos, 1 mayor, 4 menores. Falta la prueba con usuarios. |
