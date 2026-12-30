"""Módulo 5 — Dashboard Streamlit del Sistema Hípico.

Ejecutar con:  streamlit run src/app.py

Arriba se elige la semana en el calendario y la reunión (se carga sola);
un PDF de gaveta sirve como respaldo. Tres pestañas:

- **Reunión**: cabecera, indicadores, efectividad del modelo y tarjetas
  con el podio del modelo en cada carrera.
- **Carrera**: botones por carrera, tarjetas de caballos con mantilla y
  barra de probabilidad, gráfico modelo vs. mercado, cuotas editables,
  video de la carrera y ficha de cada caballo en una ventana.
- **En vivo**: próxima carrera con sus picks y la señal en vivo.
"""

from __future__ import annotations

import logging
import sys
import tempfile
from datetime import date, timedelta
from html import escape
from pathlib import Path
from urllib.parse import quote

# ``streamlit run src/app.py`` agrega ``src/`` al path, no la raíz del repo.
RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

# Streamlit Cloud actualiza solo app.py en caliente y puede dejar módulos
# src.* viejos en memoria. Solo se descartan cuando algún archivo en src/
# cambia realmente en disco, preservando cachés de módulo (OCR, OpenRouter,
# rate limiter) y parches en tests durante los reruns normales.
_SRC_MTIMES = tuple(
    (p.name, p.stat().st_mtime_ns)
    for p in sorted((RAIZ / "src").glob("*.py"))
)
_SRC_MTIMES_PREV = getattr(sys, "_sistema_hipico_src_mtimes", None)
if _SRC_MTIMES_PREV is not None and _SRC_MTIMES_PREV != _SRC_MTIMES:
    for _mod in [m for m in sys.modules if m == "src" or m.startswith("src.")]:
        del sys.modules[_mod]
sys._sistema_hipico_src_mtimes = _SRC_MTIMES

from src import (  # noqa: E402
    animalitos,
    archivo,
    chat_ia,
    hipodromos_usa,
    laboratorio,
    ocr_gaceta,
    telegram,
    ui,
)
from src.modelo import MODELO_PATH, NOMBRES, Predictor, entrenar_desde_archivo  # noqa: E402
from src.analisis import (  # noqa: E402
    AVISOS_FUENTE,
    agrupar_por_carrera,
    analizar_carrera,
    combinaciones_5y6,
    efectividad_modelo,
    fuente_probabilidades,
    overround,
    parsear_cuotas_rapidas,
    pronostico_carrera,
)
from src.database import (  # noqa: E402
    delete_race_video,
    get_race_video,
    get_setting,
    init_db,
    save_race_video,
    set_setting,
)
from src.gaceta_web import (  # noqa: E402
    GacetaWebError,
    fetch_meeting,
    list_meetings,
    meeting_to_records,
    meetings_for_week,
    scratched,
    week_range,
)
from src.pdf_extractor import extract_races  # noqa: E402
from src.scraper import enrich_horse  # noqa: E402
from src.videos import (  # noqa: E402
    EXTENSIONES_VIDEO,
    SENALES_OFICIALES,
    busqueda_youtube,
    ruta_video_subido,
    tipo_video,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DB_PATH = str(RAIZ / "data" / "hipico.db")
CSV_DIR = str(RAIZ / "data" / "enrichment")
DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
ESTADOS = {"finished": "finalizada", "scheduled": "por_correr", "active": "en_curso"}
FORMATO = {
    "Cuota": "{:.2f}",
    "Prob. modelo": "{:.1%}",
    "Prob. mercado": "{:.1%}",
    "Edge": "{:+.1%}",
    "Kelly": "{:.3f}",
    "Prob. 1er pick": "{:.1%}",
    "Llegada": "{:.0f}",
}


# ---------------------------------------------------------------- utilidades


@st.cache_data(ttl=900, show_spinner=False)
def _reuniones_publicadas() -> list[dict]:
    return list_meetings()


def _firma_archivo() -> tuple:
    """Cambia cuando hay reuniones archivadas nuevas o un modelo nuevo."""
    rutas = sorted(p.name for p in archivo.ARCHIVO_DIR.glob("*.json.gz"))
    mtime = MODELO_PATH.stat().st_mtime if MODELO_PATH.exists() else 0
    return (tuple(rutas), mtime)


@st.cache_resource(show_spinner=False)
def _predictor_cache(firma: tuple) -> Predictor | None:
    return Predictor.desde_archivo()


def _predictor() -> Predictor | None:
    """Modelo entrenado + estadísticas, con el historial de la reunión cargada."""
    predictor = _predictor_cache(_firma_archivo())
    if predictor is not None and st.session_state.get("registros"):
        predictor.incorporar(st.session_state["registros"])
    return predictor


@st.cache_data(show_spinner=False)
def _laboratorio_cache(firma: tuple) -> dict | None:
    return laboratorio.cargar()


def _laboratorio() -> dict | None:
    """Resultado precalculado del laboratorio (``data/laboratorio.json``)."""
    mtime = laboratorio.LABORATORIO_PATH.stat().st_mtime if laboratorio.LABORATORIO_PATH.exists() else 0
    return _laboratorio_cache((mtime,))


def _fecha_corta(d: date) -> str:
    return f"{DIAS[d.weekday()]} {d:%d/%m}"


def _html(fragmento: str) -> None:
    st.markdown(fragmento, unsafe_allow_html=True)


@st.cache_resource(show_spinner=False)
def _parche_pwa() -> None:
    """Deja la app instalable con su propio logo (una sola vez por proceso).

    En contenedores de solo lectura (p. ej. ciertos despliegues cloud)
    se omite silenciosamente sin ensuciar los logs.
    """
    try:
        import streamlit as _paquete

        estatico = Path(_paquete.__file__).resolve().parent / "static"
        index = estatico / "index.html"
        html = index.read_text(encoding="utf-8")
        if 'rel="manifest"' not in html:
            index.write_text(
                html.replace(
                    "</head>",
                    '<link rel="manifest" href="app/static/manifest.json"></head>',
                ),
                encoding="utf-8",
            )
        icono = RAIZ / "src" / "static" / "icon.png"
        favicon = estatico / "favicon.png"
        if icono.exists() and (
            not favicon.exists() or favicon.read_bytes() != icono.read_bytes()
        ):
            favicon.write_bytes(icono.read_bytes())
    except OSError as exc:
        logger.debug("No se pudo parchear manifest/favicon de Streamlit: %s", exc)
    except Exception:  # noqa: BLE001
        logger.debug("Parche PWA omitido", exc_info=True)


@st.cache_resource(show_spinner=False)
def _init_db_una_vez(ruta: str) -> bool:
    init_db(ruta)
    return True


def _inyectar_css() -> None:
    """CSS Dark Tech Keynote × Sports Telestrator + tipografías + manifest PWA."""
    _html(
        ui.FONTS_HTML
        + '<link rel="manifest" href="app/static/manifest.json">'
        '<meta name="theme-color" content="#05080F">'
        '<meta name="mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        '<meta name="apple-mobile-web-app-title" content="Hípico">'
        '<link rel="apple-touch-icon" href="app/static/icon-180.png">'
    )
    _html(ui.CSS + (
        "<style>.stApp{background:"
        "radial-gradient(960px 460px at 78% -8%, rgba(59,157,255,.18), transparent 60%),"
        "radial-gradient(720px 380px at 14% 8%, rgba(16,185,129,.06), transparent 55%),"
        "linear-gradient(rgba(255,255,255,.024) 1px, transparent 1px),"
        "linear-gradient(90deg, rgba(255,255,255,.024) 1px, transparent 1px),"
        "linear-gradient(180deg, #05080F 0%, #070C17 55%, #05080F 100%) !important;"
        "background-size: auto, auto, 48px 48px, 48px 48px, auto !important;}</style>"
    ))


def _estado(caballos: list[dict]) -> str | None:
    crudo = caballos[0].get("race_status")
    return ESTADOS.get(crudo, crudo) if crudo else None


def _cuotas_carrera(numero: int, caballos: list[dict]) -> list[float | None]:
    cuotas = st.session_state["cuotas"]
    return [cuotas.get((numero, c["horse_name"])) for c in caballos]


def _cargar_registros(
    registros: list[dict],
    origen: str,
    meta: dict,
    conservar_cuotas: bool = False,
) -> None:
    """Guarda una nueva gaceta en la sesión y actualiza/reinicia las cuotas."""
    previas = dict(st.session_state.get("cuotas") or {}) if conservar_cuotas else {}
    st.session_state["registros"] = registros
    st.session_state["origen"] = origen
    st.session_state["meta"] = meta
    nuevas: dict[tuple[int, str], float | None] = {}
    for r in registros:
        clave = (r.get("race_number") or 0, r["horse_name"])
        cuota_nueva = r.get("odds")
        if conservar_cuotas and cuota_nueva is None and clave in previas:
            nuevas[clave] = previas[clave]
        else:
            nuevas[clave] = cuota_nueva
    st.session_state["cuotas"] = nuevas
    if not conservar_cuotas:
        st.session_state.pop("carrera_sel", None)
        st.session_state.pop("m_carrera", None)


def _ir_a_carrera(numero: int) -> None:
    """Desde la lista de carreras del resumen, abre la sección Carrera."""
    st.session_state["m_sec"] = "Carrera"
    st.session_state["m_carrera"] = numero


def _tabla(filas: list[dict]) -> None:
    df = pd.DataFrame(filas)
    formato = {k: v for k, v in FORMATO.items() if k in df.columns}

    def resaltar(fila: pd.Series) -> list[str]:
        color = "background-color: rgba(16,185,129,.18)" if fila.get("Value bet") else ""
        return [color] * len(fila)

    st.dataframe(df.style.apply(resaltar, axis=1).format(formato, na_rep="-"), hide_index=True)


# ------------------------------------------------------------ carga de datos


def _obtener_reuniones() -> list[dict]:
    """Reuniones de la web + archivo propio; guarda el error para no
    reintentar en cada clic."""
    if "reuniones" not in st.session_state:
        try:
            with st.spinner("Consultando reuniones publicadas..."):
                web = _reuniones_publicadas()
            st.session_state.pop("reuniones_error", None)
        except GacetaWebError as exc:
            web = []
            st.session_state["reuniones_error"] = str(exc)
        st.session_state["reuniones"] = archivo.unir_con_web(web, archivo.listar())
    return st.session_state["reuniones"]


def _ir_a_ultima(fecha: date) -> None:
    st.session_state["semana"] = fecha


def _reintentar() -> None:
    _reuniones_publicadas.clear()
    st.session_state.pop("reuniones", None)


def _cargar_reunion_web(reunion: dict) -> None:
    datos = archivo.buscar(reunion["id"])
    if datos is None:
        try:
            with st.spinner("Descargando inscritos, historial y traqueos..."):
                datos = fetch_meeting(reunion["id"])
        except GacetaWebError as exc:
            st.error(f"No se pudo cargar la reunión: {exc}")
            return
        if archivo.terminada(datos):
            try:
                archivo.guardar_reunion(datos)
            except OSError as exc:
                logger.warning("No se pudo archivar la reunión: %s", exc)
    _cargar_registros(
        meeting_to_records(datos),
        f"web_{reunion['id']}",
        {
            "kicker": f"Reunión {reunion['number']}",
            "track": reunion["track"],
            "date": reunion["date"],
            "number": reunion["number"],
            "retirados": scratched(datos),
            "reunion_id": reunion["id"],
        },
    )


def _preparar_selector() -> list[dict]:
    """Reuniones disponibles + estado inicial del calendario (sin dibujar widgets)."""
    reuniones = _obtener_reuniones()
    if st.session_state.get("reuniones_error"):
        st.warning(
            "No se pudo leer la gaceta web; se muestran las reuniones del archivo. "
            f"Detalle: {st.session_state['reuniones_error']}"
        )
        st.button("Reintentar", on_click=_reintentar)

    # Tras leer una gaceta escaneada: mostrar su reunión sin volver a cargarla.
    if "_semana_pendiente" in st.session_state:
        st.session_state["semana"] = st.session_state.pop("_semana_pendiente")
        pendiente = st.session_state.pop("_reunion_pendiente")
        st.session_state["reunion_sel"] = pendiente
        st.session_state["_reunion_prev"] = pendiente

    if "semana" not in st.session_state:
        hoy = date.today()
        st.session_state["semana"] = (
            hoy if meetings_for_week(hoy, reuniones) or not reuniones
            else reuniones[0]["date"]
        )
    return reuniones


def _aviso_ocr() -> None:
    aviso = st.session_state.get("_aviso_ocr")
    if aviso and st.session_state.get("registros"):
        texto, faltan = aviso
        st.success(texto)
        if faltan:
            detalle = "; ".join(f"C{n}: {', '.join(f)}" for n, f in sorted(faltan.items()))
            st.caption(f"Sin cuota (escríbelas a mano en la carrera): {detalle}")
        if st.button("Ocultar aviso"):
            st.session_state.pop("_aviso_ocr")
            st.rerun()


def _selector_gaceta(offline: bool) -> None:
    """Vista Laptop: barra superior limpia con semana, reunión, PDF y vista."""
    reuniones = _preparar_selector()
    with st.container(key="pc_bar"):
        col_fecha, col_reunion, col_pdf, col_vista = st.columns(
            [1.1, 2.3, 0.85, 0.75], vertical_alignment="bottom"
        )
        with col_fecha:
            dia = st.date_input("Semana", key="semana", format="DD/MM/YYYY")
        with col_reunion:
            semana = _selector_reunion(dia, reuniones)
        with col_pdf.popover("📄 Subir PDF", width="stretch"):
            _cargar_pdf(offline)
        with col_vista.popover("⚙️ Vista", width="stretch"):
            umbral_act = float(st.session_state.get("umbral", 0.05))
            st.caption(
                f"Umbral value bet actual: **{umbral_act:.0%}** "
                "(ajústalo en el panel izquierdo `>`)."
            )
            if st.button("📱 Cambiar a vista celular", key="pc_top_movil", width="stretch"):
                st.session_state["_vista_forzada"] = "movil"
                st.rerun()
            if st.button("📲 Instalar como app", key="pc_top_instalar", width="stretch"):
                st.session_state["_mostrar_instalar"] = True
                st.rerun()
            if st.button("↻ Recargar lista de reuniones", key="pc_top_reload", width="stretch"):
                _reintentar()
                st.rerun()
    _aviso_ocr()
    _nota_semana(dia, reuniones, semana)


def _nota_semana(dia: date, reuniones: list[dict], semana: list[dict]) -> None:
    if reuniones and not semana:
        lunes, domingo = week_range(dia)
        fechas = [r["date"] for r in reuniones]
        st.caption(
            f"Semana del {_fecha_corta(lunes)} al {_fecha_corta(domingo)}. La web "
            f"conserva reuniones del {min(fechas):%d/%m/%Y} al {max(fechas):%d/%m/%Y}."
        )


# --------------------------------------------------------------- EE.UU.


SLOTS_USA = {
    "today": "Hoy",
    "tomorrow": "Mañana",
    "future": "Próximos días",
    "past": "Carreras pasadas",
}


@st.cache_data(ttl=1800, show_spinner=False)
def _tarjetas_usa() -> list[dict]:
    """Tarjetas de todos los hipódromos publicados por Equibase."""
    return hipodromos_usa.list_meetings()


def _cargar_tarjeta_usa(
    reunion: dict,
    usar_cache: bool = True,
    conservar_cuotas: bool = False,
) -> bool:
    """Descarga una tarjeta USA y la pone como reunión activa."""
    try:
        with st.spinner(
            f"Descargando la tarjeta de {reunion['track_name']} "
            "(Equibase, todas las carreras)..."
        ):
            datos = hipodromos_usa.fetch_meeting(dict(reunion), usar_cache=usar_cache)
    except hipodromos_usa.HipodromosUsaError as exc:
        st.error(f"No se pudo cargar la tarjeta: {exc}")
        return False
    fecha = reunion["date"]
    if isinstance(fecha, str):
        fecha = date.fromisoformat(fecha[:10])
    _cargar_registros(
        hipodromos_usa.meeting_to_records(datos),
        f"usa_{reunion['track_code']}_{fecha:%Y%m%d}",
        {
            "kicker": "EE.UU. · Equibase",
            "track": reunion["track_name"],
            "date": fecha,
            "number": None,
            "retirados": hipodromos_usa.scratched(datos),
            "usa_reunion": reunion,
        },
        conservar_cuotas=conservar_cuotas,
    )
    if not conservar_cuotas:
        st.session_state["m_sec"] = "Resumen"
    return True


def _panel_usa(clave: str) -> None:
    """Selector de tarjeta USA: día (hoy/mañana/futuro) + filtro + hipódromo."""
    try:
        tarjetas = _tarjetas_usa()
    except hipodromos_usa.HipodromosUsaError as exc:
        st.error(f"No se pudo leer el índice de Equibase: {exc}")
        if st.button("Reintentar", key=f"usa_retry_{clave}"):
            _tarjetas_usa.clear()
            st.rerun()
        return
    c_cap, c_ref = st.columns([4, 1], vertical_alignment="center")
    c_cap.caption(
        "Datos oficiales de Equibase (entries): bolsa, distancia, "
        "superficie, jinete, entrenador, peso (lbs) y línea matutina. La M/L "
        "se usa como cuota del mercado para los value bets."
    )
    if c_ref.button("↻ Actualizar", key=f"usa_refresh_{clave}", width="stretch"):
        _tarjetas_usa.clear()
        st.rerun()

    dias = [s for s in SLOTS_USA if any(r["slot"] == s for r in tarjetas)]
    slot = st.radio(
        "Día", dias, format_func=lambda s: SLOTS_USA[s],
        key=f"usa_slot_{clave}", horizontal=True,
    )
    filtro = st.text_input(
        "Filtrar hipódromo",
        key=f"usa_q_{clave}",
        placeholder="Ej. Gulfstream, Santa Anita, Parx...",
    ).strip().lower()
    opciones = [
        r for r in tarjetas
        if r["slot"] == slot and (
            not filtro
            or filtro in r["track_name"].lower()
            or filtro in r["track_code"].lower()
        )
    ]
    if not opciones:
        st.info("Ningún hipódromo coincide con ese filtro en el día elegido.")
        return
    sel = st.selectbox(
        "Hipódromo",
        opciones,
        key=f"usa_track_{clave}",
        format_func=lambda r: (
            f"{r['track_name']} ({r['track_code']}) · {r['date']:%d/%m/%Y}"
            + (f" · {r['country']}" if r["country"] != "USA" else "")
        ),
    )
    if st.button(
        "Cargar tarjeta", key=f"usa_load_{clave}",
        type="primary", width="stretch",
    ):
        if _cargar_tarjeta_usa(sel):
            st.rerun()


def _selector_reunion(dia: date, reuniones: list[dict]) -> list[dict]:
    """Selector de reunión de la semana con carga automática al cambiar."""
    semana = meetings_for_week(dia, reuniones)
    if semana:
        opciones = {r["id"]: r for r in semana}
        if st.session_state.get("reunion_sel") not in opciones:
            st.session_state["reunion_sel"] = semana[-1]["id"]
        sel = st.selectbox(
            "Reunión",
            list(opciones),
            key="reunion_sel",
            format_func=lambda i: (
                f"{_fecha_corta(opciones[i]['date'])} · {opciones[i]['track']} · "
                f"Reunión {opciones[i]['number']}"
            ),
        )
        # Carga automática al cambiar de reunión (sin pisar un PDF cargado).
        if sel != st.session_state.get("_reunion_prev"):
            st.session_state["_reunion_prev"] = sel
            _cargar_reunion_web(opciones[sel])
    elif reuniones:
        st.button(
            f"Sin reuniones esa semana · ir a la última ({reuniones[0]['date']:%d/%m})",
            on_click=_ir_a_ultima,
            args=(reuniones[0]["date"],),
        )
    return semana


def _nombres_reunion(fecha: date | None) -> tuple[dict | None, dict[int, list[str]]]:
    """Reunión (web/archivo) de esa fecha y sus ejemplares por carrera."""
    reunion = next(
        (r for r in st.session_state.get("reuniones", []) if r["date"] == fecha), None
    )
    if reunion is None:
        return None, {}
    _cargar_reunion_web(reunion)
    nombres: dict[int, list[str]] = {}
    for r in st.session_state.get("registros") or []:
        nombres.setdefault(r["race_number"], []).append(r["horse_name"])
    return reunion, nombres


def _leer_cuotas_escaneadas(tmp_path: str) -> None:
    """PDF escaneado: OCR de las cuotas ML + reunión de la web de esa fecha."""
    if not ocr_gaceta.disponible():
        st.warning(
            "El PDF es una imagen escaneada. Para leer sus cuotas instala el OCR: "
            "`pip install rapidocr_onnxruntime==1.4.4`."
        )
        return
    reunion_usada: dict = {}

    def nombres(fecha: date | None) -> dict[int, list[str]]:
        reunion, por_carrera = _nombres_reunion(fecha)
        reunion_usada.update(reunion or {})
        return por_carrera

    pdf_bytes = Path(tmp_path).read_bytes()
    resultado = ocr_gaceta.leer_cache(pdf_bytes)
    if resultado is not None:
        nombres(resultado.get("fecha"))
        st.caption("Este PDF ya fue leído antes: se usan las cuotas guardadas.")
    else:
        barra = st.progress(0.0, text="Preparando OCR (la primera vez tarda un poco)...")

        def progreso(etapa: str, i: int, n: int) -> None:
            barra.progress(i / n, text=f"{etapa}: {i}/{n}")

        resultado = ocr_gaceta.leer_gaceta(tmp_path, nombres, progreso)
        barra.empty()
        ocr_gaceta.guardar_cache(pdf_bytes, resultado)
    if not reunion_usada:
        fecha = resultado["fecha"]
        st.warning(
            "Se leyó la gaceta pero no hay una reunión de la web/archivo con la "
            f"fecha {fecha:%d/%m/%Y}." if fecha else
            "No se pudo leer la fecha de la gaceta escaneada."
        )
        return
    st.session_state["cuotas"].update(resultado["cuotas"])
    st.session_state["_semana_pendiente"] = reunion_usada["date"]
    st.session_state["_reunion_pendiente"] = reunion_usada["id"]
    carreras = agrupar_por_carrera(st.session_state["registros"])
    faltan = {
        n: [c["horse_name"] for c in cab if (n, c["horse_name"]) not in resultado["cuotas"]]
        for n, cab in carreras.items()
    }
    st.session_state["_aviso_ocr"] = (
        f"Gaceta escaneada leída: {len(resultado['cuotas'])} cuotas ML en "
        f"{len(resultado['carreras'])} carreras de la reunión del "
        f"{reunion_usada['date']:%d/%m/%Y}. Ya están puestas en cada carrera.",
        {n: f for n, f in faltan.items() if f},
    )
    st.rerun()


def _cargar_pdf(offline: bool) -> None:
    pdf_subido = st.file_uploader("PDF de gaveta", type=["pdf"])
    st.caption("Si la gaceta es escaneada, se leen sus cuotas ML (tarda unos minutos).")
    if pdf_subido is None or not st.button("Analizar PDF", type="primary"):
        return
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_subido.getbuffer())
        tmp_path = tmp.name
    try:
        with st.spinner("Extrayendo caballos..."):
            registros = extract_races(tmp_path)
            for r in registros:
                r["enrichment"] = enrich_horse(
                    r["horse_name"], DB_PATH, offline=offline, csv_dir=CSV_DIR
                )
        if not registros:
            _leer_cuotas_escaneadas(tmp_path)
            return
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ in {"RerunException", "StopException"}:
            raise
        logger.exception("Fallo al procesar el PDF")
        st.error(f"No se pudo procesar el PDF: {exc}")
        return
    finally:
        Path(tmp_path).unlink(missing_ok=True)
    _cargar_registros(
        registros,
        f"pdf_{pdf_subido.name}",
        {"kicker": "Gaceta PDF", "track": pdf_subido.name, "date": None,
         "number": None, "retirados": []},
    )


# -------------------------------------------------------------------- videos


def _panel_video(
    track: str | None,
    fecha_iso: str | None,
    carrera: int | None,
    reunion: int | None,
    web_url: str | None,
    clave: str,
    en_dialogo: bool = False,
    por_correr: bool = False,
) -> None:
    """Reproductor de la carrera + formulario para guardar un video."""
    if not (track and fecha_iso and carrera):
        st.caption("Videos disponibles para reuniones cargadas desde la web.")
        return
    alcance = "fragment" if en_dialogo else "app"
    guardado = get_race_video(DB_PATH, track, fecha_iso, carrera)
    fuente = web_url or guardado
    tipo = tipo_video(fuente)

    if tipo in {"youtube", "archivo"}:
        inicio = st.number_input(
            "Empezar en (segundos)", min_value=0, step=5, key=f"{clave}_inicio"
        )
        st.video(fuente, start_time=int(inicio))
    elif tipo == "enlace":
        st.link_button("Abrir video de la carrera", fuente, type="primary")
    elif por_correr:
        st.info("Esta carrera aún no se corre: mírala en la pestaña **En vivo**.")
    else:
        st.caption("Aún no hay video para esta carrera.")

    if guardado and st.button("Quitar video guardado", key=f"{clave}_quitar"):
        delete_race_video(DB_PATH, track, fecha_iso, carrera)
        st.rerun(scope=alcance)

    fecha_txt = f"{date.fromisoformat(fecha_iso):%d/%m/%Y}"
    st.link_button(
        "Buscar la carrera en YouTube",
        busqueda_youtube(track, fecha_txt, carrera, reunion),
    )
    with st.expander("Agregar o cambiar video", expanded=False):
        with st.form(f"{clave}_form", clear_on_submit=True, border=False):
            enlace = st.text_input("Enlace (YouTube, MP4, Facebook...)")
            subido = st.file_uploader(
                "o sube un archivo de video",
                type=[e.lstrip(".") for e in EXTENSIONES_VIDEO],
            )
            if st.form_submit_button("Guardar video", type="primary"):
                if subido is not None:
                    destino = ruta_video_subido(track, fecha_iso, carrera, subido.name)
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_bytes(subido.getbuffer())
                    save_race_video(DB_PATH, track, fecha_iso, carrera, str(destino))
                    st.rerun(scope=alcance)
                elif tipo_video(enlace):
                    save_race_video(DB_PATH, track, fecha_iso, carrera, enlace.strip())
                    st.rerun(scope=alcance)
                else:
                    st.error("Escribe un enlace válido (http/https) o sube un archivo.")


# --------------------------------------------------------------- pestañas


def _subtitulo_carrera(caballos: list[dict]) -> str | None:
    """Resumen breve de superficie/bolsa/hora para tarjetas (p. ej. EE.UU.)."""
    c0 = caballos[0]
    partes = [
        p
        for p in (c0.get("surface"), c0.get("purse"), c0.get("post_time"))
        if p
    ]
    return " · ".join(str(p) for p in partes) or None


def _calcular_resumen_reunion(
    carreras: dict[int, list[dict]], umbral: float, predictor: Predictor | None
) -> tuple[dict[int, list[dict]], list[dict]]:
    """Calcula una sola vez el análisis por carrera y su tabla resumen."""
    analisis_por_carrera: dict[int, list[dict]] = {}
    resumen: list[dict] = []
    for numero, caballos in carreras.items():
        filas = analizar_carrera(
            caballos, _cuotas_carrera(numero, caballos), umbral, predictor
        )
        analisis_por_carrera[numero] = filas
        ganador = next(
            (c["horse_name"] for c in caballos if c.get("finish_position") == 1), None
        )
        resumen.append(
            {
                "Carrera": numero or "-",
                "Dist.": ui.formato_distancia(caballos[0].get("distance")) or None,
                "Inscritos": len(caballos),
                "1er pick": filas[0]["Caballo"],
                "Prob. 1er pick": filas[0]["Prob. modelo"],
                "2do pick": filas[1]["Caballo"] if len(filas) > 1 else None,
                "Value bets": ", ".join(f["Caballo"] for f in filas if f["Value bet"]) or None,
                "Ganador real": ganador,
            }
        )
    return analisis_por_carrera, resumen


def _tab_reunion(umbral: float) -> None:
    registros = st.session_state["registros"]
    meta = st.session_state["meta"]
    carreras = agrupar_por_carrera(registros)
    estados = [_estado(c) for c in carreras.values()]
    chips = [ui.chip(f"{len(carreras)} carreras", "info")]
    if estados.count("por_correr"):
        chips.append(ui.chip(f"{estados.count('por_correr')} por correr", "por_correr"))
    if estados.count("finalizada"):
        chips.append(ui.chip(f"{estados.count('finalizada')} finalizadas", "finalizada"))
    subtitulo = ui.fecha_larga(meta["date"]).capitalize() if meta.get("date") else "Gaceta cargada desde PDF"
    _html(ui.hero(meta["kicker"], str(meta["track"]).title(), subtitulo, chips))

    predictor = _predictor()
    analisis_por_carrera, resumen = _calcular_resumen_reunion(carreras, umbral, predictor)

    n_value = sum(len(r["Value bets"].split(", ")) for r in resumen if r["Value bets"])
    efect = _efectividad_honesta(registros, meta, predictor)
    cols = st.columns(4)
    cols[0].metric("Inscritos", len(registros), border=True)
    cols[1].metric("Retirados", len(meta.get("retirados") or []), border=True)
    cols[2].metric("Value bets", n_value, border=True, help="Requiere escribir cuotas en la pestaña Carrera.")
    if efect["corridas"]:
        cols[3].metric(
            "1er pick ganó",
            f"{efect['aciertos_1']}/{efect['corridas']}",
            f"Top 3: {efect['aciertos_top3']}/{efect['corridas']}",
            delta_color="off",
            border=True,
            help="Carreras ya corridas en que el favorito del modelo ganó; "
                 "abajo, cuántas veces el ganador estuvo entre sus 3 picks. "
                 + efect["nota"],
        )
    else:
        cols[3].metric("Carreras", len(carreras), border=True)

    st.subheader("Podio del modelo por carrera")
    opciones_filtro = ["Todas"]
    if estados.count("por_correr"):
        opciones_filtro.append("Por correr")
    if estados.count("finalizada"):
        opciones_filtro.append("Finalizadas")
    if n_value:
        opciones_filtro.append("Con value bets")
    filtro_reu = "Todas"
    if len(opciones_filtro) > 2:
        filtro_reu = st.radio(
            "Filtrar carreras",
            opciones_filtro,
            horizontal=True,
            key=f"filtro_reu_{st.session_state['origen']}",
            label_visibility="collapsed",
        )
    st.caption("Abre la pestaña **Carrera** para ver cada caballo, el gráfico y el video.")

    visibles = []
    for numero, caballos in carreras.items():
        est = _estado(caballos)
        filas = analisis_por_carrera[numero]
        vbs = [f["Caballo"] for f in filas if f["Value bet"]]
        if filtro_reu == "Por correr" and est == "finalizada":
            continue
        if filtro_reu == "Finalizadas" and est != "finalizada":
            continue
        if filtro_reu == "Con value bets" and not vbs:
            continue
        visibles.append((numero, caballos, est, filas, vbs))

    n_cols = 2 if len(visibles) <= 4 else 3
    grid = st.columns(n_cols)
    for i, (numero, caballos, est, filas, vbs) in enumerate(visibles):
        ganador = next((c["horse_name"] for c in caballos if c.get("finish_position") == 1), None)
        with grid[i % n_cols]:
            _html(ui.race_card(
                numero or "-",
                caballos[0].get("distance"),
                est,
                filas,
                ganador,
                vbs,
                subtitulo=_subtitulo_carrera(caballos),
            ))

    if meta.get("retirados"):
        with st.expander(f"Retirados ({len(meta['retirados'])})"):
            for r in meta["retirados"]:
                st.write(f"Carrera {r['race_number']}: {r['horse_name']}")
    with st.expander("Tabla resumen"):
        _tabla(resumen)


def _efectividad_honesta(registros: list[dict], meta: dict, predictor: Predictor | None) -> dict:
    """Aciertos del modelo en la reunión sin "hacer trampa".

    Si la reunión se usó para entrenar el modelo, se toma el resultado de
    la validación cronológica del laboratorio (modelo entrenado solo con
    reuniones anteriores). Si es nueva, se calcula en vivo.
    """
    fecha = meta.get("date")
    hasta = predictor.modelo.hasta if predictor else ""
    if predictor and fecha and fecha.isoformat() <= hasta:
        for fila in (_laboratorio() or {}).get("reuniones", []):
            if fila["Fecha"] == fecha and fila["Hipódromo"] == meta.get("track"):
                return {"corridas": fila["Carreras"], "aciertos_1": fila["Nuevo 1er"],
                        "aciertos_top3": fila["Nuevo top3"],
                        "nota": "Medido sin que el modelo conociera esta reunión."}
        efect = efectividad_modelo(registros)
        return {**efect, "nota": "Modelo de forma (la reunión se usó para entrenar)."}
    return {**efectividad_modelo(registros, predictor), "nota": "Modelo entrenado."}


@st.dialog("Ficha del caballo", width="large")
def _ficha(info: dict, fila: dict, caballos: list[dict] | None = None) -> None:
    chips = []
    if fila.get("Value bet"):
        chips.append(ui.chip(f"Value bet {fila['Edge']:+.0%}", "value"))
    if info.get("finish_position"):
        chips.append(ui.chip(f"Llegó {info['finish_position']}°", "acierto" if info["finish_position"] == 1 else "finalizada"))
    _html(
        f'<div style="display:flex;gap:.8rem;align-items:center;margin-bottom:.6rem">'
        f'{ui.saddle(fila.get("N°"))}<div><div style="font-size:1.4rem;font-weight:800">'
        f'{ui.escape(info["horse_name"])}</div>{"".join(chips)}</div></div>'
    )
    cols = st.columns(4)
    cols[0].metric("Prob. modelo", ui.pct(fila["Prob. modelo"]), border=True)
    unidad_peso = "Lbs" if info.get("weight_lbs") else "Kg"
    peso_val = f"{info['weight']:g}" if info.get("weight") else "-"
    cols[1].metric(unidad_peso, peso_val, border=True)
    cols[2].metric("Puesto (PP)", info.get("post_position") or "-", border=True)
    if info.get("record"):
        cols[3].metric("Récord año", info["record"], border=True, help="carreras-ganadas")
    elif info.get("morning_line") or info.get("live_odds"):
        cols[3].metric(
            "Cuota M/L",
            info.get("live_odds") or info.get("morning_line"),
            border=True,
            help="Cuota en vivo o línea de la mañana (Equibase)",
        )
    else:
        cols[3].metric("Récord año", "-", border=True, help="carreras-ganadas")

    st.caption(
        f"Jinete: {info.get('jockey') or '-'} · Entrenador: {info.get('trainer') or '-'}"
        f" · Stud/Origen: {info.get('stud') or '-'}"
    )
    detalles_usa = [
        p
        for p in (
            f"Edad/Sexo: {info['age']}/{info['sex']}"
            if info.get("age") and info.get("sex")
            else None,
            f"Med.: {info['medication']}" if info.get("medication") else None,
            f"Claiming: ${info['claiming_price']:,.0f}"
            if info.get("claiming_price")
            else None,
            f"Superficie: {info['surface']}" if info.get("surface") else None,
            f"Bolsa: {info['purse']}" if info.get("purse") else None,
        )
        if p
    ]
    if detalles_usa:
        st.caption(" · ".join(detalles_usa))
    if info.get("pedigree"):
        st.caption(f"Pedigree: {info['pedigree']}")

    predictor = _predictor()
    if predictor and caballos and predictor.aplica(caballos):
        aportes = predictor.explicar(caballos, caballos.index(info))
        if aportes:
            st.markdown("**Por qué el modelo le da esta probabilidad**")
            graf_ap = ui.grafico_aportes(aportes)
            if graf_ap is not None:
                st.altair_chart(graf_ap, width="stretch")
            favor = [n for n, v in aportes if v > 0][:4]
            contra = [n for n, v in aportes if v < 0][:4]
            c1, c2 = st.columns(2)
            c1.markdown("A favor: " + (", ".join(favor) or "-"))
            c2.markdown("En contra: " + (", ".join(contra) or "-"))

    historial = info.get("history") or []
    grafico = ui.grafico_forma(historial)
    if grafico is not None:
        st.markdown("**Forma reciente** (1° arriba)")
        st.altair_chart(grafico, width="stretch")
    if historial:
        st.markdown("**Últimas actuaciones**")
        df = pd.DataFrame(historial)
        st.dataframe(df.drop(columns=["Video"], errors="ignore"), hide_index=True)

        st.markdown("**Video de una actuación anterior**")
        indices = list(range(len(historial)))
        elegido = st.selectbox(
            "Actuación",
            indices,
            format_func=lambda i: (
                f"{historial[i]['Fecha']} · {str(historial[i].get('Hipódromo') or '').title()} · "
                f"C{historial[i].get('Carrera') or '?'} · llegó {historial[i].get('Llegada') or '?'}°"
            ),
            key=f"ficha_act_{info['horse_name']}",
        )
        h = historial[elegido]
        _panel_video(
            h.get("Hipódromo"), h.get("Fecha") or None, h.get("Carrera"), h.get("Reunión"),
            h.get("Video"), f"vh_{info['horse_name']}_{elegido}", en_dialogo=True,
        )
    if info.get("workouts"):
        st.markdown("**Traqueos**")
        st.dataframe(pd.DataFrame(info["workouts"]), hide_index=True)
    datos = (info.get("enrichment") or {}).get("data")
    if datos:
        st.markdown("**Datos enriquecidos**")
        st.json(datos)
    if not (historial or info.get("workouts") or datos):
        st.caption("Sin historial disponible para este caballo.")


def _editor_cuotas(numero: int, caballos: list[dict]) -> list[float | None]:
    """Tabla editable para escribir las cuotas decimales de una carrera."""
    cuotas = st.session_state["cuotas"]
    df = pd.DataFrame(
        {
            "N°": [c.get("dorsal") or c.get("post_position") for c in caballos],
            "Caballo": [c["horse_name"] for c in caballos],
            "Cuota": _cuotas_carrera(numero, caballos),
        }
    )
    editado = st.data_editor(
        df,
        key=f"editor_{st.session_state['origen']}_{numero}",
        hide_index=True,
        disabled=["N°", "Caballo"],
        column_config={
            "Cuota": st.column_config.NumberColumn(
                "Cuota (decimal)", min_value=1.01, step=0.1, format="%.2f",
                help="3.5 significa que pagan 3.5 por cada 1 apostado.",
            )
        },
    )
    valores = [None if pd.isna(v) else float(v) for v in editado["Cuota"]]
    for c, v in zip(caballos, valores):
        cuotas[(numero, c["horse_name"])] = v
    return valores


def _aviso_fuente(caballos: list[dict]) -> None:
    """Explica por qué los % se parecen cuando no hay historial."""
    aviso = AVISOS_FUENTE.get(fuente_probabilidades(caballos, _predictor()))
    if aviso:
        st.info(aviso)


def _encabezado_carrera(numero: int, caballos: list[dict], estado: str | None) -> None:
    """Cabecera compartida entre PC y móvil con distancia y metadatos USA."""
    c0 = caballos[0]
    chips = [ui.chip(estado.replace("_", " ").capitalize(), estado)] if estado else []
    dist = ui.formato_distancia(c0.get("distance"))
    if dist:
        chips.append(ui.chip(dist, "info"))
    if c0.get("surface"):
        chips.append(ui.chip(str(c0["surface"]), "info"))
    if c0.get("purse"):
        chips.append(ui.chip(str(c0["purse"]), "info"))
    if c0.get("post_time"):
        chips.append(ui.chip(str(c0["post_time"]), "por_correr"))
    chips.append(ui.chip(f"{len(caballos)} inscritos", "info"))
    _html(
        f'<h2 style="font-family:var(--display);font-weight:800;letter-spacing:-.025em;margin:.2rem 0">'
        f'Carrera {escape(str(numero))}</h2>{"".join(chips)}'
    )
    if c0.get("race_name"):
        st.caption(c0["race_name"])
    if c0.get("conditions"):
        st.caption(c0["conditions"])
    if c0.get("wagers"):
        st.caption(f"Apuestas: {c0['wagers']}")


def _cambiar_carrera(state_key: str, nuevo_numero: int) -> None:
    st.session_state[state_key] = nuevo_numero


def _nav_carreras(
    numeros: list[int], actual: int, state_key: str, clave_cont: str
) -> None:
    """Botones grandes ◀ Anterior / Siguiente ▶ junto al indicador de carrera."""
    if len(numeros) <= 1:
        return
    idx = numeros.index(actual)
    with st.container(key=clave_cont):
        c_prev, c_mid, c_next = st.columns([1.2, 1.4, 1.2], vertical_alignment="center")
        c_prev.button(
            "◀ Anterior",
            key=f"{clave_cont}_prev",
            disabled=idx == 0,
            on_click=_cambiar_carrera,
            args=(state_key, numeros[max(idx - 1, 0)]),
            width="stretch",
        )
        c_mid.markdown(
            f'<div class="carr-ind">Carrera {idx + 1} de {len(numeros)}</div>',
            unsafe_allow_html=True,
        )
        c_next.button(
            "Siguiente ▶",
            key=f"{clave_cont}_next",
            disabled=idx == len(numeros) - 1,
            on_click=_cambiar_carrera,
            args=(state_key, numeros[min(idx + 1, len(numeros) - 1)]),
            width="stretch",
        )


def _aplicar_pegado_cuotas(
    numero: int, nombres: list[str], input_key: str, aviso_key: str
) -> None:
    """Callback seguro para aplicar cuotas pegadas y limpiar el campo."""
    texto = st.session_state.get(input_key, "")
    valores = parsear_cuotas_rapidas(texto)
    if not valores:
        st.session_state[aviso_key] = (
            "warning",
            "No se reconocieron cuotas válidas (> 1.00). Usa comas o espacios.",
        )
        return
    cuotas = st.session_state["cuotas"]
    aplicadas = 0
    for nombre, val in zip(nombres, valores):
        if val is not None:
            cuotas[(numero, nombre)] = val
            aplicadas += 1
    st.session_state[input_key] = ""
    st.session_state[aviso_key] = (
        "success",
        f"{aplicadas} cuotas aplicadas en Carrera {numero}.",
    )


def _pegado_rapido_cuotas(numero: int, caballos: list[dict], clave: str) -> None:
    """Permite pegar todas las cuotas de una carrera en una sola línea."""
    input_key = f"paste_q_{clave}_{numero}"
    aviso_key = f"_aviso_q_{clave}_{numero}"
    aviso = st.session_state.pop(aviso_key, None)
    if aviso:
        tipo, msg = aviso
        (st.success if tipo == "success" else st.warning)(msg)
    c_in, c_btn = st.columns([3.2, 1], vertical_alignment="bottom")
    c_in.text_input(
        "Pegado rápido (en orden de la lista)",
        key=input_key,
        placeholder="Ej. 3/2, 5/1, 4.5, 8/1, - ...",
    )
    c_btn.button(
        "Aplicar",
        key=f"apply_q_{clave}_{numero}",
        on_click=_aplicar_pegado_cuotas,
        args=(numero, [c["horse_name"] for c in caballos], input_key, aviso_key),
        width="stretch",
    )


def _resumen_cuotas(numero: int, caballos: list[dict], cuotas: list[float | None], clave: str) -> None:
    """Muestra progreso de cuotas, overround (margen) y botón para limpiar."""
    completas = sum(1 for c in cuotas if c is not None and c > 1)
    total = len(caballos)
    ov = overround(cuotas)
    c_info, c_btn = st.columns([3, 1], vertical_alignment="center")
    if ov is not None:
        margen = max(ov - 1.0, 0.0)
        c_info.caption(
            f"Cuotas completas ({completas}/{total}) · Margen de casa (overround): "
            f"**{ov:.1%}** (+{margen:.1%} sobre 100%)."
        )
    elif completas:
        c_info.caption(
            f"Faltan {total - completas} de {total} cuotas válidas (> 1.00) para calcular el mercado."
        )
    if completas and c_btn.button("Limpiar cuotas", key=f"limpiar_q_{clave}_{numero}", width="stretch"):
        for c in caballos:
            st.session_state["cuotas"][(numero, c["horse_name"])] = None
        st.rerun()


def _tab_carrera(umbral: float) -> None:
    carreras = agrupar_por_carrera(st.session_state["registros"])
    meta = st.session_state["meta"]
    numeros = list(carreras)
    numero = st.pills(
        "Carrera", numeros, default=numeros[0], required=True, key="carrera_sel",
        format_func=lambda n: f"{n}" if n else "-",
    ) or numeros[0]
    _nav_carreras(numeros, numero, "carrera_sel", "nav_carr_pc")
    caballos = carreras[numero]
    estado = _estado(caballos)
    _encabezado_carrera(numero, caballos, estado)

    clave_pc = f"pc_{st.session_state['origen']}"
    with st.expander("Escribir o pegar cuotas para detectar value bets", expanded=False):
        st.caption("Introduce o pega la cuota de **todos** los caballos (decimal o fraccionaria).")
        _pegado_rapido_cuotas(numero, caballos, clave_pc)
        cuotas = _editor_cuotas(numero, caballos)
        _resumen_cuotas(numero, caballos, cuotas, clave_pc)
    filas = analizar_carrera(caballos, cuotas, umbral, _predictor())
    por_nombre = {c["horse_name"]: c for c in caballos}
    _aviso_fuente(caballos)

    value_bets = [f["Caballo"] for f in filas if f["Value bet"]]
    if value_bets:
        st.success(f"Value bets (edge > {umbral:.0%}): " + ", ".join(value_bets))

    col_cards, col_graf = st.columns([3, 2])
    with col_cards:
        prob_max = max(f["Prob. modelo"] for f in filas)
        for i, fila in enumerate(filas, start=1):
            info = por_nombre[fila["Caballo"]]
            c1, c2 = st.columns([6, 1], vertical_alignment="center")
            with c1:
                _html(ui.horse_card(fila, i, prob_max, info))
            if c2.button("Ficha", key=f"ficha_{st.session_state['origen']}_{numero}_{i}"):
                _ficha(info, fila, caballos)
    with col_graf:
        with st.container(key="carr_panel_der"):
            st.markdown("**Probabilidad de ganar**")
            st.altair_chart(ui.grafico_probabilidades(filas), width="stretch")
            if filas[0]["Prob. mercado"] is None:
                st.caption("Escribe las cuotas para comparar modelo y mercado.")

            st.markdown("**Video de la carrera**")
            _panel_video(
                meta.get("track"),
                meta["date"].isoformat() if meta.get("date") else None,
                numero,
                meta.get("number"),
                caballos[0].get("race_video"),
                f"vc_{st.session_state['origen']}_{numero}",
                por_correr=estado in {"por_correr", "en_curso"},
            )

    with st.expander("Tabla detallada"):
        _tabla(filas)


def _tab_en_vivo() -> None:
    _html('<h2 style="font-family:var(--display);font-weight:800;letter-spacing:-.025em;margin:.2rem 0">'
          '<span class="live-dot"></span>En vivo</h2>')

    registros = st.session_state.get("registros")
    if registros:
        carreras = agrupar_por_carrera(registros)
        proxima = next(
            ((n, c) for n, c in carreras.items() if _estado(c) in {"por_correr", "en_curso"}),
            None,
        )
        if proxima:
            numero, caballos = proxima
            filas = analizar_carrera(
                caballos, _cuotas_carrera(numero, caballos), predictor=_predictor()
            )
            st.markdown("**Próxima carrera de la reunión cargada**")
            _html(ui.race_card(numero, caballos[0].get("distance"), _estado(caballos), filas))
        else:
            st.caption("Todas las carreras de la reunión cargada ya se corrieron.")

    col_video, col_links = st.columns([3, 1.3])
    with col_video:
        senal = get_setting(DB_PATH, "url_en_vivo")
        tipo = tipo_video(senal)
        if tipo in {"youtube", "archivo"}:
            st.video(senal, autoplay=True, muted=True)
        elif tipo == "enlace":
            st.link_button("Abrir señal en vivo", senal, type="primary")
        else:
            st.info(
                "Pega abajo el enlace de la transmisión (por ejemplo un YouTube "
                "Live del INH o de un canal hípico) y se reproducirá aquí."
            )
        with st.form("form_en_vivo", border=False):
            nuevo = st.text_input("Enlace de la señal en vivo", value=senal or "")
            if st.form_submit_button("Guardar señal"):
                if not nuevo.strip() or tipo_video(nuevo):
                    set_setting(DB_PATH, "url_en_vivo", nuevo.strip() or None)
                    st.rerun()
                else:
                    st.error("Enlace no válido (debe empezar por http:// o https://).")
    with col_links:
        st.markdown("**Señales oficiales**")
        for nombre, url in SENALES_OFICIALES:
            st.link_button(nombre, url, width="stretch")
        st.link_button(
            "Buscar en YouTube",
            "https://www.youtube.com/results?search_query=INH+en+vivo+La+Rinconada",
            width="stretch",
        )
        st.caption(
            "La transmisión es propiedad del INH. El sistema solo enlaza o "
            "reproduce la señal desde su origen."
        )


def _actualizar_y_reentrenar() -> None:
    try:
        with st.spinner("Archivando reuniones nuevas, reentrenando y evaluando..."):
            resumen = archivo.sincronizar()
            modelo = entrenar_desde_archivo()
            laboratorio.guardar(laboratorio.evaluar_archivo())
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fallo al reentrenar")
        st.error(f"No se pudo actualizar: {exc}")
        return
    st.session_state.pop("reuniones", None)
    st.success(
        f"{resumen['nuevas']} reuniones nuevas archivadas · modelo reentrenado "
        f"con {modelo.n_carreras} carreras."
    )


def _tab_laboratorio() -> None:
    st.markdown("### Laboratorio del modelo")
    st.caption(
        "Validación cronológica: para cada reunión el modelo se entrena **solo "
        "con las reuniones anteriores**, como si fuera ese domingo. Estos son "
        "los aciertos que se habrían obtenido de verdad."
    )
    if not archivo.listar():
        st.info("El archivo histórico está vacío. Pulsa el botón para crearlo.")
        if st.button("Crear archivo y entrenar", type="primary"):
            _actualizar_y_reentrenar()
        return

    lab = _laboratorio()
    if lab is None:
        st.info("Aún no hay evaluación guardada. Pulsa el botón para calcularla.")
        if st.button("Evaluar y entrenar", type="primary"):
            _actualizar_y_reentrenar()
        return
    t = lab["totales"]
    n = t["carreras"]
    desde, hasta = lab["rango"]
    st.caption(
        f"Archivo: {lab['n_reuniones']} reuniones del {desde:%d/%m/%Y} al "
        f"{hasta:%d/%m/%Y}. Evaluadas: {n:.0f} carreras (las 3 primeras "
        "reuniones solo sirven para entrenar)."
    )
    if not n:
        st.info("Hacen falta al menos 4 reuniones archivadas para evaluar.")
        return

    cols = st.columns(3)
    cols[0].metric("Modelo entrenado · 1er pick", f"{t['nuevo_1'] / n:.0%}",
                   f"Top 3: {t['nuevo_3'] / n:.0%}", delta_color="off", border=True)
    cols[1].metric("Modelo de forma · 1er pick", f"{t['actual_1'] / n:.0%}",
                   f"Top 3: {t['actual_3'] / n:.0%}", delta_color="off", border=True)
    cols[2].metric("Al azar · 1er pick", f"{t['azar_1'] / n:.0%}",
                   f"Top 3: {t['azar_3'] / n:.0%}", delta_color="off", border=True)
    mejora_forma = (t["nuevo_1"] - t["actual_1"]) / n
    factor_azar = (t["nuevo_1"] / t["azar_1"]) if t["azar_1"] else 0.0
    pred_actual = _predictor()
    info_modelo = (
        f" · Modelo activo: {pred_actual.modelo.n_carreras} carreras (hasta {pred_actual.modelo.hasta})."
        if pred_actual and pred_actual.modelo.n_carreras
        else ""
    )
    st.caption(
        f"Log-loss (menor es mejor): entrenado **{t['nuevo_ll'] / n:.3f}** · forma "
        f"**{t['actual_ll'] / n:.3f}** · Ventaja vs. forma: {mejora_forma:+.1%} · "
        f"{factor_azar:.1f}× mejor que el azar.{info_modelo}"
    )

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Calibración** · si dice X%, ¿gana X%?")
        st.altair_chart(ui.grafico_calibracion(lab["calibracion"]), width="stretch")
    with c2:
        st.markdown("**Qué pesa en el modelo actual**")
        st.altair_chart(
            ui.grafico_pesos({NOMBRES[k]: v for k, v in lab["pesos_ultimo"].items()}),
            width="stretch",
        )

    graf_ev = ui.grafico_evolucion_lab(lab["reuniones"])
    if graf_ev is not None:
        st.markdown("**Evolución acumulada del 1er pick**")
        st.altair_chart(graf_ev, width="stretch")

    st.markdown("**Resultados por reunión**")
    df = pd.DataFrame(lab["reuniones"])
    df["Fecha"] = pd.to_datetime(df["Fecha"]).dt.strftime("%d/%m/%Y")
    st.dataframe(df, hide_index=True)

    st.divider()
    st.caption(
        "El archivo y el modelo se actualizan solos cada semana en la nube "
        "(GitHub Actions). Aquí puedes forzarlo a mano."
    )
    if st.button("Actualizar archivo y reentrenar"):
        _actualizar_y_reentrenar()


def _tab_usa() -> None:
    """Pestaña EE.UU.: elegir hipódromo y cargar su tarjeta Equibase."""
    st.markdown("### Hipódromos de EE.UU. y Canadá")
    _panel_usa("pc")
    if st.session_state.get("registros") and st.session_state["meta"].get(
        "usa_reunion"
    ):
        meta = st.session_state["meta"]
        st.success(
            f"Tarjeta cargada: {meta['track']} · {meta['date']:%d/%m/%Y}. "
            "Analízala en las pestañas Reunión, Carrera y Domingo."
        )


# -------------------------------------------------------------- animalitos


def _sorteos_hoy(slug: str) -> list[dict]:
    """Sorteos de hoy (caché de 15 min); ``[]`` y aviso si la fuente falla."""
    forzar = st.session_state.pop("an_hoy_forzar", False)
    try:
        return animalitos.sorteos_dia(slug, animalitos.hoy_ve(), usar_cache=not forzar)
    except animalitos.AnimalitosError as exc:
        st.warning(f"No se pudieron leer los sorteos de hoy: {exc}")
        return animalitos.sorteos_dia(slug, animalitos.hoy_ve(), red=False)


def _panel_hoy(slug: str, previos: list[dict], sorteos_hoy: list[dict], mapa: dict) -> None:
    """Sorteos de hoy en vivo y si salió alguno de los recomendados.

    Las recomendaciones se calculan solo con días anteriores a hoy, para
    que la comparación sea honesta.
    """
    dia = animalitos.hoy_ve().weekday()
    top_dia = [f["numero"] for f in animalitos.tabla_dia(previos, dia) if f["veces"]][:animalitos.TOP_DIA]
    top_hora = {
        h["hora"]: [f["numero"] for f in h["top"]]
        for h in animalitos.pronostico_horas(previos, dia)
    }
    res = animalitos.aciertos(
        sorteos_hoy, top_dia, top_hora, len(animalitos.animales(previos))
    )
    for f in res["filas"]:
        f["imagen"] = f.get("imagen") or (mapa.get(f["numero"]) or {}).get("imagen")
    salidas = {f.get("hora") for f in res["filas"]}
    pendientes = [h for h in top_hora if h not in salidas]

    t1, t2 = st.columns([4, 1])
    t1.markdown(
        f'<span class="live-dot"></span>**Hoy en vivo** · {ui.fecha_larga(animalitos.hoy_ve())}',
        unsafe_allow_html=True,
    )
    if t2.button("↻ Refrescar", key="an_hoy_btn", width="stretch"):
        st.session_state["an_hoy_forzar"] = True
        st.rerun()
    if not res["filas"] and not pendientes:
        st.caption("Todavía no hay sorteos hoy en esta lotería.")
        return
    _html(ui.resultados_hoy(res["filas"], pendientes))
    if res["sorteos"]:
        st.caption(
            f"De {res['sorteos']} sorteos, {res['dia']} salieron del top {len(top_dia)} del día "
            f"(el azar daría ~{res['esperado']:.1f}) y {res['hora']} del top 3 de su "
            "hora. Se actualiza cada 15 min o con «Refrescar»."
        )


def _tab_animalitos() -> None:
    """Animalitos: historial real de sorteos y estadísticas por día."""
    st.markdown("### Animalitos de Venezuela")
    st.caption(
        "Historial real de sorteos (ResultadosVenezuela): qué animalitos "
        "se repiten más cada día de la semana, enjaulados y rachas. Los "
        "sorteos son aleatorios — el historial no garantiza resultados."
    )
    c1, c2, c3 = st.columns([2, 1, 1])
    slug = c1.selectbox(
        "Lotería", list(animalitos.LOTERIAS),
        format_func=lambda s: animalitos.LOTERIAS[s], key="an_lot",
    )
    semanas = c2.selectbox(
        "Historial", [4, 8, 12, 26], index=3,
        format_func=lambda s: f"{s} semanas", key="an_sem",
    )
    # Sin pulsar nada se carga el archivo del repositorio (sin red); el
    # botón completa los días que falten pidiéndolos a la fuente.
    actualizar = c3.button("Actualizar", key="an_cargar", width="stretch")
    datos = st.session_state.get("animalitos")
    if actualizar or not datos or (datos.get("slug"), datos.get("semanas")) != (slug, semanas):
        barra = st.progress(0.0) if actualizar else None
        try:
            sorteos = animalitos.historial(
                slug, semanas * 7, red=actualizar,
                progreso=(lambda i, t: barra.progress(i / t)) if barra else None,
            )
        except animalitos.AnimalitosError as exc:
            st.error(str(exc))
            return
        finally:
            if barra:
                barra.empty()
        datos = {"slug": slug, "semanas": semanas, "sorteos": sorteos}
        st.session_state["animalitos"] = datos
    if not datos.get("sorteos"):
        st.info("No hay historial guardado de esta lotería: pulsa «Actualizar».")
        return
    hoy = animalitos.hoy_ve()
    previos = [s for s in datos["sorteos"] if s["fecha"] < hoy.isoformat()]
    sorteos_hoy = _sorteos_hoy(slug)
    sorteos = previos + sorteos_hoy
    nombre_lot = animalitos.LOTERIAS.get(slug, slug)
    mapa = animalitos.mapa_animales(slug, sorteos, red=actualizar)
    res = animalitos.resumen(sorteos)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Sorteos", res["sorteos"])
    m2.metric("Días", res["dias"])
    m3.metric("Animalitos", res["animales"])
    m4.metric("Periodo", f"{res['desde'][5:]}→{res['hasta'][5:]}")

    _panel_hoy(slug, previos, sorteos_hoy, mapa)

    # Por defecto se analiza mañana: "qué sale un miércoles" si mañana lo es.
    manana = (hoy + timedelta(days=1)).weekday()
    d1, d2 = st.columns(2)
    dia = d1.selectbox(
        "Día a analizar", range(7), index=manana,
        format_func=lambda i: animalitos.DIAS[i], key="an_dia",
    )
    horas = animalitos.horas_disponibles(sorteos, dia)
    hora = d2.selectbox(
        "Sorteo", ["Todas las horas"] + horas, key="an_hora",
    )
    tabla = animalitos.tabla_dia(
        sorteos, dia, None if hora == "Todas las horas" else hora
    )
    nombre_dia = animalitos.DIAS[dia]
    dia_plural = nombre_dia.lower()
    if not dia_plural.endswith("s"):
        dia_plural += "s"
    top = animalitos.TOP_DIA
    st.markdown(f"**Los {top} que más han salido los {dia_plural}**")
    for f in tabla:
        f["imagen"] = (mapa.get(f["numero"]) or {}).get("imagen")
    _html(ui.tira_animalitos(tabla[:top]))
    graf_an = ui.grafico_animalitos(tabla)
    if graf_an is not None:
        with st.expander("Gráfico de frecuencias vs. azar (1/N)", expanded=False):
            st.altair_chart(graf_an, width="stretch")
            st.caption("La línea discontinua ámbar marca la probabilidad teórica uniforme (1/N).")
    ef = animalitos.efectividad_dia(previos, top)
    if ef["tasa"] is not None:
        st.caption(
            f"Se basa en cuántas veces salió cada animalito un {nombre_dia.lower()} "
            f"en las últimas {semanas} semanas. **Prueba honesta** de este método "
            f"(cada día elegido solo con días anteriores, {ef['dias']} días): en el "
            f"**{ef['tasa']:.1%}** de los sorteos salió uno de los {top}; elegir {top} "
            f"al azar da **{ef['azar']:.1%}**. Si no supera al azar, el sorteo no "
            "tiene memoria: úsalo como guía, no como garantía."
        )

    with st.expander("¿Qué método va mejor?"):
        comp = animalitos.comparar_estrategias(previos, top)
        filas = [
            {
                "Método": r["nombre"],
                "Días": r["evaluados"],
                "Sorteos": r["sorteos"],
                "Aciertos": r["aciertos"],
                "Tasa": ui.pct(r["tasa"]) if r["tasa"] is not None else "—",
                "Azar": ui.pct(r["azar"]) if r["azar"] is not None else "—",
            }
            for r in comp.values()
        ]
        st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
        vivo = animalitos.evaluar_registro(slug)
        if vivo:
            st.caption(
                "Desde que la tarea diaria empezó a registrar las predicciones: "
                + " · ".join(
                    f"{r['nombre']} {r['aciertos']}/{r['sorteos']}"
                    for r in vivo.values()
                )
            )
        st.caption(
            "Cada día se evalúan los tres métodos eligiendo solo con días "
            "anteriores (como se usaría de verdad) y se registra la predicción "
            "antes del primer sorteo. Si ninguno supera al azar de forma "
            "consistente, es que el sorteo no tiene memoria — es la comprobación "
            "de que el seguimiento funciona, no una mejora de las probabilidades."
        )

    with st.expander(f"Pronóstico por hora · {dia_plural}", expanded=True):
        _html(ui.pronostico_horas(animalitos.pronostico_horas(sorteos, dia), mapa))
        st.caption(
            "Los 3 que más salieron en cada sorteo ese día (veces/sorteos). "
            "Cada hora tiene ~1 sorteo por semana: muestra pequeña, "
            "solo orientativo."
        )
    df = pd.DataFrame(
        [
            {
                "#": f["numero"],
                "Animalito": f["nombre"],
                "Veces": f["veces"],
                "Días que salió": f["dias"],
                f"Sorteos ({nombre_dia})": f["sorteos"],
                "Prob. est.": ui.pct(f["prob"]),
                "Prob. teórica": ui.pct(f["prob_teorica"]),
            }
            for f in tabla
        ]
    )
    st.dataframe(df, hide_index=True, width="stretch")
    st.caption(
        f"De {tabla[0]['sorteos'] if tabla else 0} sorteos de {nombre_lot} "
        f"un {nombre_dia.lower()}. Prob. est. = frecuencia del día con "
        "suavizado; la teórica es el azar puro (1/N)."
    )

    e1, e2 = st.columns(2)
    with e1:
        st.markdown("**Enjaulados** (más tiempo sin salir)")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "#": e["numero"], "Animalito": e["nombre"],
                        "Sin salir": f"{e['dias_sin_salir']} días",
                        "Última vez": e["ultima_vez"],
                    }
                    for e in animalitos.enjaulados(sorteos, 8)
                ]
            ),
            hide_index=True, width="stretch",
        )
    with e2:
        st.markdown("**Calientes** (últimos 7 días)")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "#": c["numero"], "Animalito": c["nombre"],
                        "Veces": c["veces"],
                    }
                    for c in animalitos.calientes(sorteos)
                ]
            ),
            hide_index=True, width="stretch",
        )

    top5 = [f for f in tabla if f["veces"]][:5]
    if top5:
        texto = (
            f"ANIMALITOS {nombre_lot.upper()} · datos de los {dia_plural}\n"
            + "\n".join(
                f"{f['numero']} {f['nombre']} — salió {f['veces']}x de "
                f"{f['sorteos']} sorteos"
                for f in top5
            )
            + "\nFrecuencias históricas — uso informativo, no garantía."
        )
        st.link_button(
            "Compartir por WhatsApp",
            f"https://wa.me/?text={quote(texto)}",
            width="stretch",
        )


# ------------------------------------------------------------------ domingo


def _pronosticos(umbral: float | None = None) -> list[dict]:
    """Pronóstico por carrera pendiente de la reunión cargada."""
    registros = st.session_state.get("registros")
    if not registros:
        return []
    umbral_ef = float(
        st.session_state.get("umbral", 0.05) if umbral is None else umbral
    )
    predictor = _predictor()
    salida = []
    for numero, caballos in agrupar_por_carrera(registros).items():
        estado = _estado(caballos)
        if estado == "finalizada":
            continue
        filas = analizar_carrera(
            caballos, _cuotas_carrera(numero, caballos), umbral_ef, predictor
        )
        salida.append(
            {
                "numero": numero,
                "caballos": caballos,
                "estado": estado,
                "dist": caballos[0].get("distance"),
                "surface": caballos[0].get("surface"),
                "post_time": caballos[0].get("post_time"),
                "filas": filas,
                **pronostico_carrera(filas),
            }
        )
    return salida


def _texto_pronostico(prons: list[dict], meta: dict) -> str:
    """Texto plano del pronóstico, listo para WhatsApp/Telegram."""
    fecha = meta.get("date")
    titulo = f"PRONÓSTICO {str(meta.get('track', '')).title()}"
    titulo += f" {fecha:%d/%m/%Y}" if fecha else ""
    lineas = [titulo, ""]
    for x in prons:
        top = " · ".join(
            f"{f['Caballo']} {ui.pct(f['Prob. modelo'])}" for f in x["top3"]
        )
        dist = ui.formato_distancia(x["dist"]) or "?"
        lineas.append(f"C{x['numero']} ({dist} · {x['confianza']}): {top}")
        lineas.append(f"   5y6: {', '.join(x['combo_nombres'])}")
    lineas += ["", "Estimaciones del modelo — uso informativo, no garantía."]
    return "\n".join(lineas)


def _recargar_reunion() -> None:
    """Vuelve a descargar la reunión web/tarjeta USA saltando la caché local."""
    meta = st.session_state.get("meta") or {}
    if meta.get("usa_reunion"):
        ok = _cargar_tarjeta_usa(
            dict(meta["usa_reunion"]), usar_cache=False, conservar_cuotas=True
        )
        if ok:
            st.session_state["_aviso_recarga"] = (
                "Tarjeta actualizada en vivo: retirados y cuotas al día."
            )
            st.rerun()
        return
    reunion_id = meta.get("reunion_id")
    if not reunion_id:
        st.warning("Solo se pueden refrescar reuniones cargadas desde la web.")
        return
    reuniones = _obtener_reuniones()
    reunion = next((r for r in reuniones if r["id"] == reunion_id), None)
    if reunion is None:
        st.error("La reunión ya no aparece en el archivo/web.")
        return
    try:
        with st.spinner("Descargando datos actualizados sin caché..."):
            datos = fetch_meeting(reunion_id, usar_cache=False)
    except GacetaWebError as exc:
        st.error(f"No se pudo actualizar: {exc}")
        return
    _cargar_registros(
        meeting_to_records(datos),
        f"web_{reunion_id}",
        {
            "kicker": f"Reunión {reunion['number']}",
            "track": reunion["track"],
            "date": reunion["date"],
            "number": reunion["number"],
            "retirados": scratched(datos),
            "reunion_id": reunion_id,
        },
        conservar_cuotas=True,
    )
    st.session_state["_aviso_recarga"] = (
        "Reunión actualizada en vivo: retirados y estado al día (se conservaron tus cuotas)."
    )
    st.rerun()


def _tab_domingo() -> None:
    st.markdown("### Pronóstico del domingo")
    st.caption(
        "Favoritos del modelo por carrera pendiente, nivel de confianza, "
        "combinación sugerida para el 5y6 y exacta más probable."
    )
    aviso_recarga = st.session_state.pop("_aviso_recarga", None)
    if aviso_recarga:
        st.success(aviso_recarga)
    if not st.session_state.get("registros"):
        st.info("Carga una reunión para ver el pronóstico.")
        return
    prons = _pronosticos()
    if not prons:
        st.info("Todas las carreras de esta reunión ya se corrieron.")
        return
    meta = st.session_state["meta"]

    altas = sum(1 for x in prons if x["confianza"] == "Alta")
    ultimas_6 = prons[-6:] if len(prons) >= 6 else prons
    combos = combinaciones_5y6(ultimas_6)
    _html(ui.tiles([
        ("Pendientes", len(prons), f"{altas} con confianza alta"),
        ("Cuadro 5y6", f"{combos:,}", f"últimas {len(ultimas_6)} carreras"),
        ("Retirados", len(meta.get("retirados") or []), "en la reunión"),
        ("Fuente", str(meta.get("track") or "").title()[:18], None),
    ]))

    c1, c2, c3 = st.columns(3)
    if c1.button("Actualizar retirados", width="stretch"):
        _recargar_reunion()
    texto = _texto_pronostico(prons, meta)
    c2.link_button(
        "Compartir por WhatsApp",
        f"https://wa.me/?text={quote(texto)}",
        width="stretch",
    )
    if telegram.configurado():
        if c3.button("Enviar por Telegram", width="stretch"):
            with st.spinner("Enviando pronóstico..."):
                try:
                    telegram.enviar(texto)
                    st.success("Pronóstico enviado por Telegram.")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"No se pudo enviar: {exc}")
    else:
        c3.caption("Telegram sin configurar (ver Ajustes/secrets).")

    st.divider()
    confianzas_presentes = {x["confianza"] for x in prons}
    filtro_conf = "Todas"
    if len(confianzas_presentes) > 1:
        filtro_conf = st.radio(
            "Filtrar por confianza",
            ["Todas", "Alta y Media", "Solo Alta"],
            horizontal=True,
            key=f"dom_conf_{st.session_state['origen']}",
            label_visibility="collapsed",
        )
    visibles = [
        x
        for x in prons
        if filtro_conf == "Todas"
        or (filtro_conf == "Alta y Media" and x["confianza"] in {"Alta", "Media"})
        or (filtro_conf == "Solo Alta" and x["confianza"] == "Alta")
    ]
    if not visibles:
        st.info("Ninguna carrera pendiente cumple ese nivel de confianza.")
        return

    if _vista() == "movil":
        for x in visibles:
            _html(ui.domingo_card(x))
            st.button(
                f"Abrir Carrera {x['numero']} →",
                key=f"m_dom_go_{st.session_state['origen']}_{x['numero']}",
                on_click=_ir_a_carrera,
                args=(x["numero"],),
                width="stretch",
            )
    else:
        grid = st.columns(2)
        for i, x in enumerate(visibles):
            with grid[i % 2]:
                _html(ui.domingo_card(x))


# ------------------------------------------------------------------- chat IA

_PREGUNTAS_RAPIDAS = [
    "¿Cuál es el favorito más sólido de la jornada?",
    "Resume la combinación sugerida para el 5y6",
    "¿Hay algún value bet en la reunión cargada?",
    "¿Qué tan bien acierta el modelo según el laboratorio?",
]


def _contexto_chat() -> str:
    """Resumen compacto del sistema para el prompt del chat.

    Incluye la reunión cargada (top caballos por carrera, cuotas,
    value bets, retirados, confianza, ganador real), animalitos si están
    cargados y los totales del laboratorio.
    """
    umbral_ef = float(st.session_state.get("umbral", 0.05))
    lab = _laboratorio()
    totales = ""
    if lab and lab.get("totales"):
        t = lab["totales"]
        if t["carreras"]:
            totales = (
                f"LABORATORIO ({t['carreras']:.0f} carreras evaluadas, modelo "
                "reentrenado solo con reuniones anteriores): el 1er pick "
                f"acierta {t['nuevo_1'] / t['carreras']:.0%} y el top-3 "
                f"{t['nuevo_3'] / t['carreras']:.0%} (al azar: "
                f"{t['azar_1'] / t['carreras']:.0%} / "
                f"{t['azar_3'] / t['carreras']:.0%})."
            )

    lineas: list[str] = []
    registros = st.session_state.get("registros")
    if registros:
        meta = st.session_state["meta"]
        lineas.append(
            f"REUNIÓN CARGADA: {meta.get('kicker', '')} · "
            f"{str(meta.get('track', '')).title()} · {meta.get('date', '')} "
            f"(umbral value bet: {umbral_ef:.0%})".rstrip(" ·")
        )
        retirados = meta.get("retirados") or []
        if retirados:
            ret_txt = ", ".join(
                f"C{r['race_number']} {r['horse_name']}" for r in retirados[:20]
            )
            lineas.append(f"RETIRADOS ({len(retirados)}): {ret_txt}")
        predictor = _predictor()
        for numero, caballos in sorted(agrupar_por_carrera(registros).items()):
            filas = analizar_carrera(
                caballos, _cuotas_carrera(numero, caballos), umbral_ef, predictor
            )
            dist = ui.formato_distancia(caballos[0].get("distance")) or "?"
            estado = _estado(caballos) or "?"
            ganador = next(
                (c["horse_name"] for c in caballos if c.get("finish_position") == 1),
                None,
            )
            top = []
            for f in filas[:3]:
                partes = [f["Caballo"], ui.pct(f["Prob. modelo"])]
                if f.get("Cuota"):
                    partes.append(f"cuota {f['Cuota']:.1f}")
                if f["Value bet"]:
                    partes.append("VALUE BET")
                if f.get("Llegada") == 1:
                    partes.append("GANÓ")
                top.append(" ".join(partes))
            extra_pron = ""
            if estado != "finalizada":
                pr = pronostico_carrera(filas)
                extra_pron = (
                    f" [Confianza {pr['confianza']} · 5y6: {', '.join(pr['combo_nombres'])}]"
                )
            lineas.append(
                f"Carrera {numero} ({dist}, {estado})"
                + (f", ganó: {ganador}" if ganador else "")
                + " -> " + " | ".join(top) + extra_pron
            )
    else:
        lineas.append("No hay ninguna reunión hípica cargada actualmente.")

    datos_an = st.session_state.get("animalitos")
    if datos_an and datos_an.get("sorteos"):
        slug = datos_an["slug"]
        res_an = animalitos.resumen(datos_an["sorteos"])
        dia_hoy = animalitos.hoy_ve().weekday()
        top_an = [
            f"{f['numero']} {f['nombre']} ({f['veces']}x)"
            for f in animalitos.tabla_dia(datos_an["sorteos"], dia_hoy)[:5]
            if f["veces"]
        ]
        lineas.append(
            f"ANIMALITOS CARGADOS: {animalitos.LOTERIAS.get(slug, slug)} "
            f"({res_an['sorteos']} sorteos, {res_an['dias']} días). "
            f"Top de hoy ({animalitos.DIAS[dia_hoy]}): {', '.join(top_an) or 'sin datos'}."
        )

    if totales:
        lineas.append(totales)
    return "\n".join(lineas)[:12000]


def _tab_chat() -> None:
    """Chat con IA (API gratuita) sobre la reunión y el sistema."""
    st.markdown("### Chat con IA")
    prov = chat_ia.proveedor()
    if prov is None:
        st.caption(
            "Modo Pollinations (gratis, sin key; puede ser lento). Para un "
            "servicio más rápido añade una key gratuita en secrets o "
            "variables de entorno: `GEMINI_API_KEY` (aistudio.google.com, "
            "~1.500 preguntas/día), `GITHUB_TOKEN`, `OPENROUTER_API_KEY` "
            "o `GROQ_API_KEY`. Si un proveedor llega a su límite, el chat "
            "salta solo al siguiente."
        )
    else:
        st.caption(
            f"Proveedor principal: {chat_ia.NOMBRES.get(prov, prov)} "
            "(gratis; salta solo al siguiente si llega al límite)."
        )

    contexto = _contexto_chat()
    historial = st.session_state.setdefault("chat_historial", [])
    for m in historial:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("fuente"):
                st.caption(m["fuente"])

    prompt_rapido = None
    if historial:
        c_limpiar, _ = st.columns([1.2, 5])
        if c_limpiar.button("Limpiar conversación", width="stretch"):
            historial.clear()
            st.rerun()
    elif st.session_state.get("registros"):
        st.caption("Preguntas rápidas:")
        cols = st.columns(2)
        for idx, sugerencia in enumerate(_PREGUNTAS_RAPIDAS):
            if cols[idx % 2].button(
                sugerencia, key=f"chat_sug_{idx}", width="stretch"
            ):
                prompt_rapido = sugerencia
    else:
        st.caption("Carga una reunión (botón Semana/PDF) para que el chat tenga datos de los caballos.")

    pregunta = st.chat_input("Pregunta sobre las carreras, los caballos o los pronósticos...") or prompt_rapido
    if not pregunta:
        return
    historial.append({"role": "user", "content": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)
    fuente_txt = None
    with st.chat_message("assistant"):
        with st.spinner("Pensando..."):
            try:
                res = chat_ia.chatear_con_meta(pregunta, historial[:-1], contexto)
                respuesta = res["texto"]
                fuente_txt = f"Respondido por {res['proveedor']} ({res['modelo']})"
            except chat_ia.ChatError as exc:
                respuesta = f"No pude responder: {exc}"
            except Exception as exc:  # noqa: BLE001
                logger.exception("Fallo el chat con IA")
                respuesta = f"Error inesperado del chat: {exc}"
        st.markdown(respuesta)
        if fuente_txt:
            st.caption(fuente_txt)
    historial.append({"role": "assistant", "content": respuesta, "fuente": fuente_txt})


# -------------------------------------------------------------- vista móvil

SECCIONES_MOVIL = [
    "Resumen", "Domingo", "Carrera", "USA", "Anim.", "En vivo", "Lab",
    "Chat", "Config",
]
ICONOS_SEC = {
    "Resumen": "🏠", "Domingo": "🏇", "Carrera": "🏁", "USA": "🇺🇸",
    "Anim.": "🐾", "En vivo": "📺", "Lab": "📊", "Chat": "💬", "Config": "⚙️",
}
ETIQUETAS_SEC = {
    "Resumen": "Resumen", "Domingo": "Domingo", "Carrera": "Carrera",
    "USA": "EE.UU.", "Anim.": "Animalitos", "En vivo": "En vivo",
    "Lab": "Laboratorio", "Chat": "Chat IA", "Config": "Ajustes",
}


def _vista() -> str:
    """``"movil"`` o ``"pc"`` según dónde se abre la app.

    Orden: forzada en sesión (tests), ``?vista=movil|pc``, User-Agent del
    navegador. Si no se puede saber, se usa la vista PC (la CSS ya es
    responsiva como respaldo).
    """
    forzada = st.session_state.get("_vista_forzada")
    if forzada in {"movil", "pc"}:
        return forzada
    try:
        pedido = str(st.query_params.get("vista", "") or "")
    except Exception:  # noqa: BLE001
        pedido = ""
    if pedido in {"movil", "pc"}:
        return pedido
    try:
        ua = st.context.headers.get("User-Agent") or ""
    except Exception:  # noqa: BLE001  (AppTest, ejecución sin navegador)
        ua = ""
    return "movil" if ui.es_movil(ua) else "pc"


BARRA_MOVIL = [
    ("Resumen", "🏠\nInicio"),
    ("Domingo", "🏇\nDomingo"),
    ("Carrera", "🏁\nCarrera"),
    ("Anim.", "🐾\nAnimal."),
    ("Chat", "💬\nChat"),
]


def _barra_inferior_movil(seccion: str) -> None:
    """Barra fija en la parte inferior con 5 accesos directos al pulgar."""
    with st.container(key="m_bar"):
        cols = st.columns(len(BARRA_MOVIL))
        for col, (nombre, etiqueta) in zip(cols, BARRA_MOVIL):
            if col.button(
                etiqueta,
                key=f"m_bar_{nombre}",
                type="primary" if nombre == seccion else "secondary",
                width="stretch",
            ):
                st.session_state["m_sec"] = nombre
                st.session_state["m_nav_abierto"] = False
                st.rerun()


def _selector_rapido_movil(reuniones: list[dict]) -> None:
    """Cambia entre las reuniones de la semana actual con 1 toque."""
    dia = st.session_state.get("semana")
    semana = meetings_for_week(dia, reuniones) if isinstance(dia, date) else []
    reunion_actual = (st.session_state.get("meta") or {}).get("reunion_id")
    with st.container(key="m_jornadas"):
        n_botones = len(semana) + 1
        cols = st.columns(n_botones)
        for col, r in zip(cols, semana):
            pista = str(r.get("track") or "").title().replace("Nacional De ", "")
            etiqueta = f"{DIAS[r['date'].weekday()]} · {pista[:14]}"
            activo = r["id"] == reunion_actual
            if col.button(
                etiqueta,
                key=f"m_jor_{r['id']}",
                type="primary" if activo else "secondary",
                width="stretch",
            ):
                st.session_state["reunion_sel"] = r["id"]
                st.session_state["_reunion_prev"] = r["id"]
                _cargar_reunion_web(r)
                st.rerun()
        if cols[-1].button("📅 Semana / PDF", key="m_jor_cfg", width="stretch"):
            st.session_state["m_sec"] = "Config"
            st.rerun()


def _vista_movil() -> None:
    """Layout pensado para el teléfono: barra superior, barra inferior
    fija al alcance del pulgar y menú completo ☰."""
    reuniones = _preparar_selector()
    meta = st.session_state.get("meta") or {}
    if meta.get("date"):
        sub = f"{str(meta.get('track') or '').title()} · {meta['date']:%d/%m/%Y}"
    else:
        sub = str(meta.get("track") or "Análisis estadístico hípico")
    _html(ui.barra_superior("Sistema Hípico", sub))

    umbral = float(st.session_state.get("umbral", 0.05))
    _aviso_ocr()

    # Menú hamburguesa: cajón lateral con las 9 secciones (incluye USA, En vivo, Lab, Ajustes).
    abierto = st.session_state.setdefault("m_nav_abierto", False)
    seccion = st.session_state.setdefault("m_sec", "Resumen")
    with st.container(key="m_hamb"):
        if st.button("☰", key="m_hamb_btn", help="Menú"):
            st.session_state["m_nav_abierto"] = not abierto
            st.rerun()
    if abierto:
        with st.container(key="m_nav"):
            for nombre in SECCIONES_MOVIL:
                if st.button(
                    f"{ICONOS_SEC[nombre]}  {ETIQUETAS_SEC[nombre]}",
                    key=f"m_nav_{nombre}",
                    type="primary" if nombre == seccion else "secondary",
                    width="stretch",
                ):
                    st.session_state["m_sec"] = nombre
                    st.session_state["m_nav_abierto"] = False
                    st.rerun()

    if not st.session_state.get("registros"):
        if seccion == "Config":
            _movil_config(reuniones)
        elif seccion == "USA":
            _movil_usa()
        elif seccion == "Anim.":
            _tab_animalitos()
        elif seccion == "Lab":
            _tab_laboratorio()
        elif seccion == "Chat":
            _tab_chat()
        elif seccion == "En vivo":
            _tab_en_vivo()
        else:
            _html(ui.hero(
                "Sistema Hípico", "Análisis Estadístico de Caballos",
                "Abre el menú ☰ o elige la semana para cargar la gaceta.",
            ))
            c1, c2, c3 = st.columns(3)
            if c1.button("⚙️ Gaceta", key="m_quick_cfg", type="primary", width="stretch"):
                st.session_state["m_sec"] = "Config"
                st.rerun()
            if c2.button("🇺🇸 EE.UU.", key="m_quick_usa", width="stretch"):
                st.session_state["m_sec"] = "USA"
                st.rerun()
            if c3.button("🐾 Animal.", key="m_quick_an", width="stretch"):
                st.session_state["m_sec"] = "Anim."
                st.rerun()
        _barra_inferior_movil(seccion)
        return
    if seccion == "Domingo":
        _tab_domingo()
    elif seccion == "Config":
        _movil_config(reuniones)
    elif seccion == "USA":
        _movil_usa()
    elif seccion == "Anim.":
        _tab_animalitos()
    elif seccion == "Carrera":
        _movil_carrera(umbral)
    elif seccion == "En vivo":
        _tab_en_vivo()
    elif seccion == "Lab":
        _tab_laboratorio()
    elif seccion == "Chat":
        _tab_chat()
    else:
        _movil_resumen(umbral, reuniones)
    _barra_inferior_movil(seccion)


def _movil_usa() -> None:
    """Sección USA del móvil: selector de hipódromo Equibase."""
    st.markdown("### Hipódromos de EE.UU.")
    _panel_usa("movil")
    if st.session_state.get("registros") and st.session_state["meta"].get(
        "usa_reunion"
    ):
        meta = st.session_state["meta"]
        st.success(
            f"Tarjeta cargada: {meta['track']} · {meta['date']:%d/%m/%Y}. "
            "Abre ☰ y entra a Resumen, Domingo o Carrera para ver el análisis."
        )


def _movil_config(reuniones: list[dict]) -> None:
    """Sección Config del móvil: semana/reunión, PDF y ajustes en pantalla completa."""
    st.markdown("### Configuración")
    _html('<div class="m-h">Semana y reunión</div>')
    dia = st.date_input("Semana", key="semana", format="DD/MM/YYYY")
    semana = _selector_reunion(dia, reuniones)
    _nota_semana(dia, reuniones, semana)
    st.divider()
    _html('<div class="m-h">Gaceta en PDF</div>')
    offline = st.toggle("Enriquecimiento offline", value=True)
    _cargar_pdf(offline)
    st.divider()
    _html('<div class="m-h">Ajustes</div>')
    st.session_state.setdefault("umbral", 0.05)
    st.slider("Umbral de value bet", 0.0, 0.20, key="umbral", step=0.01)
    if st.button("💻 Cambiar a vista Laptop", key="m_a_pc", width="stretch"):
        st.session_state["_vista_forzada"] = "pc"
        st.rerun()
    if st.button("📲 Instalar app", key="m_instalar", width="stretch"):
        st.session_state["_mostrar_instalar"] = True
        st.rerun()
    st.caption("Uso informativo: no constituye recomendación de apuesta.")


def _movil_resumen(umbral: float, reuniones: list[dict] | None = None) -> None:
    """Inicio del teléfono: cambio rápido de reunión, indicadores y carreras."""
    if reuniones is not None:
        _selector_rapido_movil(reuniones)
    registros = st.session_state["registros"]
    meta = st.session_state["meta"]
    carreras = agrupar_por_carrera(registros)
    estados = [_estado(c) for c in carreras.values()]
    chips = []
    if estados.count("por_correr"):
        chips.append(ui.chip(f"{estados.count('por_correr')} por correr", "por_correr"))
    if estados.count("finalizada"):
        chips.append(ui.chip(f"{estados.count('finalizada')} finalizadas", "finalizada"))
    subtitulo = (
        ui.fecha_larga(meta["date"]).capitalize()
        if meta.get("date") else "Gaceta cargada desde PDF"
    )
    _html(ui.hero(meta["kicker"], str(meta["track"]).title(), subtitulo, chips))

    predictor = _predictor()
    analisis_por_carrera, resumen = _calcular_resumen_reunion(carreras, umbral, predictor)
    n_value = sum(len(r["Value bets"].split(", ")) for r in resumen if r["Value bets"])
    efect = _efectividad_honesta(registros, meta, predictor)
    _html(ui.tiles([
        ("Carreras", len(carreras), None),
        ("Inscritos", len(registros),
         f"{len(meta.get('retirados') or [])} retirados" if meta.get("retirados") else None),
        ("Value bets", n_value, None if n_value else "escribe cuotas en Carrera"),
        ("1er pick ganó", f"{efect['aciertos_1']}/{efect['corridas']}",
         f"Top 3: {efect['aciertos_top3']}/{efect['corridas']}"
         if efect["corridas"] else "sin carreras corridas"),
    ]))

    _html('<div class="m-h">Carreras</div>')
    with st.container(key="m_lista"):
        for numero, caballos in carreras.items():
            filas = analisis_por_carrera[numero]
            dist = ui.formato_distancia(caballos[0].get("distance"))
            dist_txt = f"{dist} · " if dist else ""
            ganador = next(
                (c["horse_name"] for c in caballos if c.get("finish_position") == 1), None
            )
            if ganador:
                etiqueta = f"C{numero or '-'} · {dist_txt}ganó {ganador}"
            else:
                vb_txt = " · ⭐ VB" if any(f["Value bet"] for f in filas) else ""
                etiqueta = (
                    f"C{numero or '-'} · {dist_txt}{filas[0]['Caballo']} · "
                    f"{ui.pct(filas[0]['Prob. modelo'])}{vb_txt}"
                )
            st.button(
                etiqueta,
                key=f"m_carr_{st.session_state['origen']}_{numero}",
                on_click=_ir_a_carrera, args=(numero,), width="stretch",
            )

    if meta.get("retirados"):
        with st.expander(f"Retirados ({len(meta['retirados'])})"):
            for r in meta["retirados"]:
                st.write(f"Carrera {r['race_number']}: {r['horse_name']}")
    with st.expander("Tabla resumen"):
        _tabla(resumen)


def _editor_cuotas_movil(numero: int, caballos: list[dict]) -> list[float | None]:
    """Cuotas en campos apilados (la tabla ancha del PC no sirve en el teléfono)."""
    cuotas = st.session_state["cuotas"]
    for i, c in enumerate(caballos):
        nombre = c["horse_name"]
        dorsal = c.get("dorsal") or c.get("post_position") or "?"
        valor = st.number_input(
            f"{dorsal} · {nombre}",
            min_value=1.01, step=0.05,
            value=cuotas.get((numero, nombre)),
            key=f"q_{st.session_state['origen']}_{numero}_{i}",
            format="%.2f", placeholder="sin cuota",
        )
        cuotas[(numero, nombre)] = valor
    return [cuotas.get((numero, c["horse_name"])) for c in caballos]


def _movil_carrera(umbral: float) -> None:
    """Una carrera a la vez: pills deslizables, tarjetas y ficha."""
    carreras = agrupar_por_carrera(st.session_state["registros"])
    meta = st.session_state["meta"]
    numeros = list(carreras)
    with st.container(key="m_pills"):
        numero = st.pills(
            "Carrera", numeros, default=numeros[0], required=True,
            key="m_carrera", format_func=lambda n: f"{n}" if n else "-",
            label_visibility="collapsed",
        ) or numeros[0]
    _nav_carreras(numeros, numero, "m_carrera", "nav_carr_m")
    caballos = carreras[numero]
    estado = _estado(caballos)
    _encabezado_carrera(numero, caballos, estado)

    clave_m = f"m_{st.session_state['origen']}"
    with st.expander("Escribir o pegar cuotas para detectar value bets", expanded=False):
        _pegado_rapido_cuotas(numero, caballos, clave_m)
        cuotas = _editor_cuotas_movil(numero, caballos)
        _resumen_cuotas(numero, caballos, cuotas, clave_m)
    filas = analizar_carrera(caballos, cuotas, umbral, _predictor())
    por_nombre = {c["horse_name"]: c for c in caballos}
    _aviso_fuente(caballos)

    value_bets = [f["Caballo"] for f in filas if f["Value bet"]]
    if value_bets:
        st.success(f"Value bets (edge > {umbral:.0%}): " + ", ".join(value_bets))

    prob_max = max(f["Prob. modelo"] for f in filas)
    for i, fila in enumerate(filas, start=1):
        info = por_nombre[fila["Caballo"]]
        _html(ui.horse_card(fila, i, prob_max, info))
        if st.button(
            "Ver ficha", key=f"m_ficha_{st.session_state['origen']}_{numero}_{i}",
            type="tertiary", width="stretch",
        ):
            _ficha(info, fila, caballos)

    with st.expander("Gráfico de probabilidades"):
        st.altair_chart(ui.grafico_probabilidades(filas), width="stretch")
        if filas[0]["Prob. mercado"] is None:
            st.caption("Escribe las cuotas para comparar modelo y mercado.")
    with st.expander("Video de la carrera"):
        _panel_video(
            meta.get("track"),
            meta["date"].isoformat() if meta.get("date") else None,
            numero, meta.get("number"), caballos[0].get("race_video"),
            f"vm_{st.session_state['origen']}_{numero}",
            por_correr=estado in {"por_correr", "en_curso"},
        )
    with st.expander("Tabla detallada"):
        _tabla(filas)


@st.dialog("Instala Sistema Hípico")
def _dialogo_instalar() -> None:
    """Ventana con los pasos para instalar la app como PWA."""
    st.markdown("Abre la app desde tu pantalla como una aplicación:")
    st.markdown(
        "**Android (Chrome):** menú **⋮** (arriba a la derecha) → "
        "**Instalar app** o **Añadir a pantalla principal**.\n\n"
        "**iPhone (Safari):** botón **compartir** → **Añadir a pantalla de inicio**.\n\n"
        "**PC (Chrome/Edge):** icono de instalar en la barra de direcciones "
        "o menú **⋮** → **Guardar y compartir → Instalar página como app**."
    )
    if st.button("Entendido", type="primary", width="stretch"):
        st.session_state["_mostrar_instalar"] = False
        st.rerun()


def _instalar_app() -> None:
    """Abre el diálogo de instalación solo cuando el usuario lo solicita."""
    if st.session_state.pop("_mostrar_instalar", False):
        _dialogo_instalar()


# ---------------------------------------------------------------------- main


def main() -> None:
    st.set_page_config(
        page_title="Sistema Hípico", layout="wide",
        page_icon=str(RAIZ / "src" / "static" / "icon.png"),
        initial_sidebar_state="collapsed",
    )
    _parche_pwa()
    _inyectar_css()
    _instalar_app()

    try:
        _init_db_una_vez(DB_PATH)
    except Exception as exc:  # noqa: BLE001
        st.error(f"No se pudo inicializar la base de datos: {exc}")
        return

    if _vista() == "movil":
        _html(ui.CSS_MOVIL)
        _vista_movil()
        return

    with st.sidebar:
        st.markdown("### Sistema Hípico")
        st.caption("Análisis estadístico de carreras · La Rinconada, Valencia y EE.UU.")
        st.session_state.setdefault("umbral", 0.05)
        umbral = st.slider(
            "Umbral de value bet", 0.0, 0.20, key="umbral", step=0.01,
        )
        offline = st.toggle(
            "Enriquecimiento offline (PDF)", value=True,
            help="Para PDFs: solo usa SQLite y CSVs locales al enriquecer.",
        )
        if st.button("📱 Cambiar a vista celular", key="pc_a_movil", width="stretch"):
            st.session_state["_vista_forzada"] = "movil"
            st.rerun()
        if st.button("📲 Instalar como app", key="pc_instalar", width="stretch"):
            st.session_state["_mostrar_instalar"] = True
            st.rerun()
        st.caption("Uso informativo: no constituye recomendación de apuesta.")

    _selector_gaceta(offline)

    tab_domingo, tab_reunion, tab_carrera, tab_vivo, tab_usa, tab_anim, tab_lab, tab_chat = st.tabs(
        ["Domingo", "Reunión", "Carrera", "En vivo", "EE.UU.",
         "Animalitos", "Laboratorio", "Chat IA"]
    )
    try:
        if st.session_state.get("registros"):
            with tab_domingo:
                _tab_domingo()
            with tab_reunion:
                _tab_reunion(umbral)
            with tab_carrera:
                _tab_carrera(umbral)
        else:
            with tab_domingo:
                st.info("Carga una reunión para ver el pronóstico del domingo.")
            with tab_reunion:
                _html(ui.hero(
                    "Sistema Hípico", "Análisis Estadístico de Caballos",
                    "Elige una semana en el calendario para cargar la gaceta.",
                ))
            with tab_carrera:
                st.info("Carga una reunión para ver el análisis por carrera.")
        with tab_vivo:
            _tab_en_vivo()
        with tab_usa:
            _tab_usa()
        with tab_anim:
            _tab_animalitos()
        with tab_lab:
            _tab_laboratorio()
        with tab_chat:
            _tab_chat()
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fallo mostrando resultados")
        st.error(f"Error mostrando el análisis: {exc}")


main()
