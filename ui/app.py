"""Interfaz mínima del prototipo (RF12, 4.2.6), con Streamlit.

Funciones: seleccionar un incidente, ver su línea temporal por servicio, lanzar el
análisis con el LLM configurado o consultar ejecuciones guardadas, y revisar las
tres hipótesis con su confianza, explicación y evidencias enlazadas con la línea
temporal. Por defecto oculta la causa real y la línea base B, para poder usarla en
la prueba de usabilidad; el «modo investigador» las muestra.

Ejecución:  streamlit run ui/app.py

Parámetros de URL opcionales, para demostraciones y capturas reproducibles:
``?datos=muestras&incidente=E2-02&rep=1&investigador=1&solo_citadas=0``. Solo fijan
los valores iniciales de los controles; no cambian el comportamiento de la interfaz.
"""

from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from rca.baseline import baseline_b
from rca.cli import build_timeline
from rca.config import REPO_ROOT, Settings, get_settings
from rca.incidents import list_incidents
from rca.llm.analyzer import analyze
from rca.llm.prompt import load_architecture
from rca.llm.providers import ProviderError, get_provider
from rca.models import AnalysisRun, Timeline
from rca.runs import load_runs, load_timeline, save_run

LANES = ["gateway", "orders", "inventory", "gateway (k8s)", "orders (k8s)", "inventory (k8s)"]
LEVEL_COLORS = {"INFO": "#8c96a3", "WARN": "#e0a526", "ERROR": "#d64541"}
FAULT_LABELS = {"crash": "Caída", "latency": "Latencia", "capacity": "Capacidad", "other": "Otro"}
CONFIDENCE_ICON = {"alta": "🟢", "media": "🟡", "baja": "🔴"}
STATUS_TEXT = {
    "grounded": ("success", "Respuesta fundamentada: todos los eventos citados existen en la línea temporal."),
    "ungrounded": ("warning", "Respuesta no fundamentada: cita eventos o componentes inexistentes."),
    "invalid_schema": ("error", "La respuesta no cumple el formato esperado."),
    "refused": ("error", "El modelo rechazó la petición."),
    "provider_error": ("error", "No se pudo obtener respuesta del proveedor."),
}

st.set_page_config(page_title="tottem-rca", page_icon="🔎", layout="wide")


# ----------------------------------------------------------------------------- datos
def settings_for(experiments_dir: Path) -> Settings:
    return get_settings().model_copy(update={"experiments_dir": experiments_dir})


@st.cache_data(show_spinner="Construyendo la línea temporal…")
def get_timeline(experiments_dir: str, incident_id: str, rebuild: bool) -> Timeline:
    settings = settings_for(Path(experiments_dir))
    saved = None if rebuild else load_timeline(settings.runs_dir, incident_id)
    return saved or build_timeline(settings, incident_id)


def timeline_frame(timeline: Timeline, cited: set[str]) -> pd.DataFrame:
    rows = []
    for e in timeline.events:
        rows.append({
            "id": e.id,
            "inicio (s)": round((e.first_ts - timeline.t0).total_seconds(), 1),
            "fin (s)": round((e.last_ts - timeline.t0).total_seconds(), 1),
            "servicio": e.service if e.source == "app" else f"{e.service} (k8s)",
            "nivel": "WARN" if e.source == "k8s" and e.level == "INFO" else e.level,
            "tipo": e.event_type,
            "error": e.error_type,
            "upstream": e.upstream or "",
            "n": e.count,
            "latencia media (ms)": e.latency_avg_ms,
            "http": ",".join(map(str, e.status_codes)),
            "mensaje": e.message,
            "citado": e.id in cited,
        })
    return pd.DataFrame(rows)


def timeline_chart(df: pd.DataFrame) -> alt.Chart:
    base = alt.Chart(df).encode(
        y=alt.Y("servicio:N", title=None, sort=LANES),
        tooltip=["id", "tipo", "error", "upstream", "n", "inicio (s)", "fin (s)", "latencia media (ms)", "mensaje"],
    )
    bars = base.mark_bar(height=14, opacity=0.75).encode(
        x=alt.X("inicio (s):Q", title="segundos respecto a t0"),
        x2="fin (s):Q",
        color=alt.Color("nivel:N", scale=alt.Scale(domain=list(LEVEL_COLORS), range=list(LEVEL_COLORS.values())),
                        legend=alt.Legend(orient="top")),
    )
    starts = base.mark_point(filled=True, size=70).encode(
        x="inicio (s):Q",
        color=alt.Color("nivel:N", scale=alt.Scale(domain=list(LEVEL_COLORS), range=list(LEVEL_COLORS.values()))),
        shape=alt.condition("datum.citado", alt.value("diamond"), alt.value("circle")),
        size=alt.condition("datum.citado", alt.value(220), alt.value(60)),
    )
    t0_rule = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(strokeDash=[4, 4]).encode(x="x:Q")
    return (bars + starts + t0_rule).properties(height=260)


# ----------------------------------------------------------------------------- parámetros de URL
QP = st.query_params


def qp_flag(name: str) -> bool | None:
    value = QP.get(name)
    return None if value is None else value.lower() in {"1", "true", "si", "sí", "yes"}


def qp_index(options: list, key, wanted: str | None) -> int:
    if wanted:
        for i, option in enumerate(options):
            if key(option) == wanted:
                return i
    return 0


# ----------------------------------------------------------------------------- barra lateral
st.sidebar.title("🔎 tottem-rca")
data_options = {"Experimentos reales": REPO_ROOT / "experiments",
                "Muestras sintéticas": REPO_ROOT / "experiments" / "samples"}
has_real = bool(list_incidents(data_options["Experimentos reales"] / "incidents"))
default_data = 0 if has_real else 1
if QP.get("datos") in {"muestras", "sinteticos"}:
    default_data = 1
elif QP.get("datos") == "reales":
    default_data = 0
data_label = st.sidebar.radio("Datos", list(data_options), index=default_data,
                              help="Las muestras sintéticas no son resultados experimentales.")
settings = settings_for(data_options[data_label])
incidents = list_incidents(settings.incidents_dir)
if not incidents:
    st.info(f"No hay incidentes en {settings.incidents_dir}. Ejecute un escenario con scenarios/run_scenario.py.")
    st.stop()

incident = st.sidebar.selectbox("Incidente", incidents,
                                index=qp_index(incidents, lambda i: i.incident_id, QP.get("incidente")),
                                format_func=lambda i: f"{i.incident_id} · {i.t0:%Y-%m-%d %H:%M:%S} UTC")
researcher = st.sidebar.toggle("Modo investigador", value=bool(qp_flag("investigador")),
                               help="Muestra la causa real y la línea base B (ocultas en la prueba de usabilidad).")
rebuild = st.sidebar.button("Recalcular línea temporal", help="Vuelve a extraer y correlacionar los eventos")

timeline = get_timeline(str(settings.experiments_dir), incident.incident_id, rebuild)

st.sidebar.divider()
runs = load_runs(settings.runs_dir, incident.incident_id)
run_labels = {f"{r.provider}/{r.model} · rep {r.repetition} · {r.created_at:%H:%M:%S}": r for r in runs}
run_options = ["—"] + list(run_labels)[::-1]
run_index = qp_index(run_options, lambda label: f"{run_labels[label].repetition}" if label in run_labels else "",
                     QP.get("rep"))
choice = st.sidebar.selectbox("Análisis guardado", run_options, index=run_index)
if st.sidebar.button(f"Analizar ahora con {settings.llm_provider}", type="primary"):
    try:
        with st.spinner("Consultando al modelo…"):
            [new_run] = analyze(timeline, get_provider(settings), load_architecture(settings.architecture_file),
                                max_output_tokens=settings.llm_max_output_tokens,
                                max_input_tokens=settings.max_input_tokens)
        save_run(new_run, settings.runs_dir)
        st.session_state["run"] = new_run
    except (ProviderError, ValueError) as exc:
        st.sidebar.error(str(exc))
run: AnalysisRun | None = run_labels.get(choice) or st.session_state.get("run")
if run is not None and run.incident_id != incident.incident_id:
    run = None

# ----------------------------------------------------------------------------- cabecera
st.header(f"Incidente {incident.incident_id}")
s = timeline.stats
c1, c2, c3, c4 = st.columns(4)
c1.metric("Alerta (t0)", f"{incident.t0:%H:%M:%S} UTC")
c2.metric("Eventos en bruto", f"{s.raw_events:,}".replace(",", "."))
c3.metric("Eventos en la línea temporal", s.in_timeline)
c4.metric("Reducción", f"{s.reduction_pct:.1f} %")
if researcher:
    gt = incident.ground_truth
    b = baseline_b(timeline)
    st.caption(f"Causa real: **{gt.component} / {gt.fault_type}** · Línea base B: "
               f"**{b.verdict.component} / {b.verdict.fault_type}** ({b.rule})" if b.verdict else "Línea base B: —")

# ----------------------------------------------------------------------------- hipótesis
cited: set[str] = set()
st.subheader("Hipótesis de causa raíz")
if run is None:
    st.info("Seleccione un análisis guardado o lance uno nuevo desde la barra lateral.")
else:
    kind, text = STATUS_TEXT[run.validation.status]
    getattr(st, kind)(text + ("\n\n" + "\n".join(f"- {i}" for i in run.validation.issues)
                              if run.validation.issues else ""))
    out = run.parsed_output or {}
    hyps = sorted(out.get("hipotesis", []), key=lambda h: h.get("rango", 99))
    cited = set(run.validation.cited_ids)
    if hyps:
        cols = st.columns(len(hyps))
        for col, h in zip(cols, hyps, strict=False):
            with col.container(border=True):
                fault = FAULT_LABELS.get(h["tipo_fallo"], h["tipo_fallo"])
                st.markdown(f"**#{h['rango']} · {h['componente']}** — {fault}")
                st.write(h.get("descripcion", ""))
                st.caption("Evidencias: " + ", ".join(f"`{e}`" for e in h.get("evidencias", [])))
        st.markdown(f"**Explicación** {CONFIDENCE_ICON.get(out.get('confianza'), '')} confianza "
                    f"*{out.get('confianza', '-')}*")
        st.write(out.get("explicacion", ""))
        if out.get("sintomas_secundarios"):
            st.caption("Síntomas secundarios: " + ", ".join(f"`{e}`" for e in out["sintomas_secundarios"]))
    st.caption(f"{run.provider} · {run.model} · prompt v{run.prompt_version} · "
               f"{run.usage.input_tokens or '-'} tokens de entrada · {run.usage.duration_s:.1f} s")

# ----------------------------------------------------------------------------- línea temporal
st.subheader("Línea temporal")
df = timeline_frame(timeline, cited)
st.altair_chart(timeline_chart(df), width="stretch")
st.caption("Barras: duración de cada ráfaga agregada. Rombos: eventos citados como evidencia. "
           "Línea discontinua: instante de la alerta (t0).")

only_cited_qp = qp_flag("solo_citadas")
only_cited = st.toggle("Mostrar solo las evidencias citadas",
                       value=bool(cited) if only_cited_qp is None else only_cited_qp and bool(cited))
view = df[df["citado"]] if only_cited and cited else df
st.dataframe(view.drop(columns=["citado"]), hide_index=True, width="stretch",
             column_config={"mensaje": st.column_config.TextColumn(width="large")})

if researcher and run is not None:
    with st.expander("Entrada exacta enviada al modelo"):
        st.code(run.system_prompt, language="markdown")
        st.code(run.user_prompt, language="markdown")
    with st.expander("Salida bruta"):
        st.code(run.raw_output or "", language="json")
