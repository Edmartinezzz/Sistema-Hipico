"""Componentes visuales del dashboard (HTML/CSS y gráficos Altair).

Funciones puras que devuelven HTML o gráficos, sin llamar a Streamlit,
para poder probarlas. ``app.py`` las renderiza con
``st.markdown(..., unsafe_allow_html=True)`` y ``st.altair_chart``.
Todo el texto dinámico se escapa con ``html.escape``.
"""

from __future__ import annotations

import re
from datetime import date
from html import escape
from typing import Any

import altair as alt
import pandas as pd

AZUL = "#3B9DFF"
AZUL_SUAVE = "#7CC4FF"
BLANCO = "#F3F7FD"
VERDE = "#10B981"
AMBAR = "#F59E0B"
ROJO = "#F43F5E"

FONTS_HTML = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800'
    '&family=Inter+Tight:wght@600;700;800&family=JetBrains+Mono:wght@500;600;700&display=swap" '
    'rel="stylesheet">'
)

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]
DIAS_LARGOS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

# Colores estándar de mantilla (fondo, texto) por número de programa.
MANTILLAS = {
    1: ("#D7263D", "#FFFFFF"), 2: ("#FFFFFF", "#111111"), 3: ("#1E5AA8", "#FFFFFF"),
    4: ("#F2D024", "#111111"), 5: ("#1F8A4C", "#FFFFFF"), 6: ("#111111", "#F2D024"),
    7: ("#F28C28", "#111111"), 8: ("#F4A6C1", "#111111"), 9: ("#3CC6C0", "#111111"),
    10: ("#6A3FA0", "#FFFFFF"), 11: ("#9AA0A6", "#D7263D"), 12: ("#A4D65E", "#111111"),
    13: ("#7B4A2D", "#FFFFFF"), 14: ("#7A1F2B", "#F2D024"), 15: ("#C8B88A", "#111111"),
    16: ("#8EC9F0", "#D7263D"),
}

CSS = """
<style>
:root {
  --stage: #05080F;
  --s1: #0B111E;
  --s2: #111A2D;
  --s3: #17233B;
  --panel: var(--s1);
  --borde: rgba(255, 255, 255, .085);
  --borde-hi: rgba(59, 157, 255, .42);
  --brillo-top: inset 0 1px 0 rgba(255, 255, 255, .07);
  --texto: #F3F7FD;
  --muted: #9BB0CC;
  --label: #6D82A3;
  --azul: #3B9DFF;
  --azul2: #7CC4FF;
  --verde: #10B981;
  --ambar: #F59E0B;
  --rojo: #F43F5E;
  --sans: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --display: 'Inter Tight', 'Inter', -apple-system, sans-serif;
  --mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  --snap: cubic-bezier(.22, 1, .36, 1);
}
html, body, [class*="css"] {font-family: var(--sans);}
.block-container {padding-top: 3.1rem; padding-bottom: 2.6rem; max-width: 1240px;}
button:focus-visible, input:focus-visible, select:focus-visible {
  outline: 2px solid var(--azul) !important; outline-offset: 2px !important;
}
@keyframes entrada {from {opacity: 0; transform: translateY(8px);}
  to {opacity: 1; transform: none;}}
@keyframes cajon {from {transform: translateX(-100%);} to {transform: translateX(0);}}
@keyframes pulse {
  0% {box-shadow: 0 0 0 0 rgba(244, 63, 94, .75);}
  70% {box-shadow: 0 0 0 9px rgba(244, 63, 94, 0);}
  100% {box-shadow: 0 0 0 0 rgba(244, 63, 94, 0);}
}

/* Botones base estilo Keynote: superficies elevadas + 1 px hairline */
.stButton button, .stLinkButton a {
  border-radius: .72rem !important; font-weight: 600 !important;
  transition: transform .14s var(--snap), border-color .16s ease,
              background .16s ease, box-shadow .16s ease !important;
}
.stButton button[kind="secondary"] {
  background: var(--s2) !important; border: 1px solid var(--borde) !important;
  box-shadow: var(--brillo-top);
}
.stButton button[kind="secondary"]:hover {
  background: var(--s3) !important; border-color: rgba(255,255,255,.16) !important;
}
.stButton button[kind="primary"] {
  box-shadow: inset 0 1px 0 rgba(255,255,255,.22), 0 6px 20px -6px rgba(59,157,255,.55) !important;
}

/* Barra de pestañas en laptop: dock modular con iconos y acento protagonista */
div[data-baseweb="tab-list"] {
  background: rgba(11, 17, 30, .92); border: 1px solid var(--borde);
  box-shadow: var(--brillo-top), 0 10px 28px rgba(0, 0, 0, .38);
  border-radius: .95rem; padding: .32rem; gap: .24rem;
  overflow-x: auto; scrollbar-width: none; margin-bottom: .9rem;
  backdrop-filter: blur(12px);
}
div[data-baseweb="tab-list"]::-webkit-scrollbar {display: none;}
div[data-baseweb="tab-highlight"], div[data-baseweb="tab-border"] {display: none !important;}
button[data-baseweb="tab"] {
  border-radius: .68rem !important; padding: .5rem .88rem !important;
  color: var(--muted) !important; font-weight: 600 !important; font-size: .88rem !important;
  border: 1px solid transparent !important; white-space: nowrap !important;
  transition: background .16s var(--snap), color .16s ease, border-color .16s ease !important;
}
button[data-baseweb="tab"]:hover {
  background: rgba(255, 255, 255, .05) !important; color: var(--texto) !important;
}
button[data-baseweb="tab"][aria-selected="true"] {
  background: linear-gradient(180deg, rgba(59,157,255,.22), rgba(59,157,255,.11)) !important;
  color: var(--texto) !important;
  border-color: var(--borde-hi) !important;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.14), 0 4px 16px -4px rgba(59,157,255,.35) !important;
}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(1) p::before {content: "🏇 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(2) p::before {content: "🏠 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(3) p::before {content: "🏁 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(4) p::before {content: "📺 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(5) p::before {content: "🇺🇸 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(6) p::before {content: "🐾 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(7) p::before {content: "📊 ";}
div[data-baseweb="tab-list"] button[data-baseweb="tab"]:nth-of-type(8) p::before {content: "💬 ";}

/* Panel superior de selección de gaceta en laptop */
.st-key-pc_bar {
  background: rgba(11, 17, 30, .84); border: 1px solid var(--borde);
  box-shadow: var(--brillo-top), 0 10px 26px rgba(0, 0, 0, .32);
  border-radius: 1rem; padding: .65rem .9rem .5rem; margin-bottom: .65rem;
  backdrop-filter: blur(12px);
}

/* Mosaico KPI: escala suiza (etiqueta mono + cifra gigante Inter Tight) */
.tiles {display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: .65rem; margin-bottom: .95rem;}
.tile {
  background: linear-gradient(180deg, rgba(17,26,45,.88), rgba(11,17,30,.96));
  border: 1px solid var(--borde); box-shadow: var(--brillo-top), 0 8px 22px rgba(0,0,0,.3);
  border-radius: .95rem; padding: .72rem .92rem; animation: entrada .28s var(--snap) both;
}
.tile .l {
  font-family: var(--mono); color: var(--label); font-size: .68rem;
  text-transform: uppercase; letter-spacing: .1em; font-weight: 600;
}
.tile .v {
  font-family: var(--display); color: var(--texto); font-size: 1.62rem;
  font-weight: 800; line-height: 1.15; letter-spacing: -.03em; margin-top: .14rem;
  font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis;
  white-space: nowrap;
}
.tile:first-child .v {color: var(--azul);}
.tile .x {color: var(--muted); font-size: .74rem; margin-top: .14rem;}

/* Botones Anterior / Siguiente carrera siempre en línea */
.st-key-nav_carr_pc [data-testid="stHorizontalBlock"],
.st-key-nav_carr_m [data-testid="stHorizontalBlock"] {
  flex-wrap: nowrap !important; gap: .45rem !important; align-items: center !important;
}
.st-key-nav_carr_pc [data-testid="stColumn"],
.st-key-nav_carr_m [data-testid="stColumn"] {min-width: 0 !important;}
.carr-ind {
  font-family: var(--mono); text-align: center; color: var(--muted);
  font-size: .78rem; font-weight: 600; letter-spacing: .06em;
  text-transform: uppercase; font-variant-numeric: tabular-nums;
}

/* Columna derecha pegajosa en Carrera (laptop) */
@media (min-width: 920px) {
  .st-key-carr_panel_der {position: sticky; top: 1rem;}
}

/* Hero Broadcast × Keynote: stage oscuro con luz radial y acento superior */
.hero {
  background:
    radial-gradient(650px 260px at 88% -10%, rgba(59, 157, 255, .24), transparent 62%),
    linear-gradient(155deg, #101B30 0%, #0A101D 58%, #070B14 100%);
  border: 1px solid var(--borde); border-radius: 1.15rem; padding: 1.35rem 1.55rem;
  margin-bottom: 1.05rem; position: relative; overflow: hidden;
  box-shadow: var(--brillo-top), 0 18px 42px rgba(0, 0, 0, .5);
  animation: entrada .32s var(--snap) both;
}
.hero::before {
  content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
  background: linear-gradient(180deg, var(--azul), rgba(59, 157, 255, .15));
}
.hero::after {
  content: ""; position: absolute; right: 1rem; top: 1rem; width: 14px; height: 14px;
  border-top: 1.5px solid rgba(124, 196, 255, .38);
  border-right: 1.5px solid rgba(124, 196, 255, .38);
  pointer-events: none;
}
.hero .kicker {
  font-family: var(--mono); color: var(--azul2); letter-spacing: .16em;
  font-size: .72rem; text-transform: uppercase; font-weight: 700;
}
.hero h1 {
  font-family: var(--display); font-size: clamp(1.5rem, 2.7vw, 2.25rem);
  font-weight: 800; letter-spacing: -.03em; margin: .2rem 0 .12rem;
  color: var(--texto); line-height: 1.1;
}
.hero .sub {color: var(--muted); font-size: .96rem; margin-bottom: .7rem;}

/* Chips semánticos estilo HUD / Telestrator */
.chip {
  display: inline-flex; align-items: center; gap: .3rem;
  font-family: var(--mono); padding: .18rem .6rem; border-radius: .45rem;
  font-size: .7rem; font-weight: 700; margin: 0 .32rem .3rem 0;
  letter-spacing: .04em; text-transform: uppercase;
  border: 1px solid transparent; white-space: nowrap;
}
.chip-por_correr {background: rgba(59,157,255,.15); color: #8FCBFF; border-color: rgba(59,157,255,.38);}
.chip-finalizada {background: rgba(255,255,255,.05); color: var(--muted); border-color: var(--borde);}
.chip-en_curso {background: rgba(244,63,94,.2); color: #FDA4AF; border-color: rgba(244,63,94,.48);}
.chip-value {background: rgba(16,185,129,.18); color: #6EE7B7; border-color: rgba(16,185,129,.45);}
.chip-acierto {background: rgba(16,185,129,.2); color: #6EE7B7; border-color: rgba(16,185,129,.5);}
.chip-alta {background: rgba(16,185,129,.18); color: #6EE7B7; border-color: rgba(16,185,129,.48);}
.chip-media {background: rgba(245,158,11,.16); color: #FCD34D; border-color: rgba(245,158,11,.42);}
.chip-baja {background: rgba(255,255,255,.05); color: var(--muted); border-color: var(--borde);}
.chip-info {background: rgba(255,255,255,.05); color: #CBD8EB; border-color: var(--borde);}

/* Mantillas oficiales con precisión geométrica */
.saddle {
  display: inline-flex; align-items: center; justify-content: center;
  width: 2.35rem; height: 2.35rem; border-radius: .52rem;
  font-family: var(--display); font-weight: 800; font-size: 1.08rem;
  box-shadow: 0 3px 10px rgba(0, 0, 0, .42), inset 0 1px 0 rgba(255, 255, 255, .25);
  flex-shrink: 0; border: 1px solid rgba(0, 0, 0, .28);
  font-variant-numeric: tabular-nums;
}
.saddle.sm {width: 1.72rem; height: 1.72rem; font-size: .85rem; border-radius: .38rem;}

/* Tarjeta resumen de carrera (Reunión) */
.race-card {
  background: linear-gradient(180deg, rgba(17,26,45,.72), rgba(11,17,30,.98));
  border: 1px solid var(--borde); border-left: 3px solid rgba(59,157,255,.45);
  border-radius: 1rem; padding: .95rem 1.05rem; height: 100%; margin-bottom: .85rem;
  box-shadow: var(--brillo-top), 0 10px 26px rgba(0, 0, 0, .34);
  animation: entrada .3s var(--snap) both;
  transition: transform .16s var(--snap), box-shadow .16s ease, border-color .16s ease;
}
.race-card:hover {
  transform: translateY(-2px); border-color: rgba(255,255,255,.16);
  border-left-color: var(--azul); box-shadow: var(--brillo-top), 0 14px 32px rgba(0,0,0,.46);
}
.race-card .head {
  display: flex; justify-content: space-between; align-items: baseline;
  gap: .5rem; margin-bottom: .25rem;
}
.race-card .num {
  font-family: var(--display); font-size: 1.38rem; letter-spacing: -.02em;
  color: var(--texto); font-weight: 800;
}
.race-card .dist {
  font-family: var(--mono); color: var(--azul2); font-size: .78rem;
  font-weight: 600; text-align: right;
}
.race-card .sub {
  font-family: var(--mono); color: var(--label); font-size: .7rem;
  margin: .05rem 0 .45rem; letter-spacing: .02em;
}
.podium-row {
  display: flex; align-items: center; gap: .55rem; padding: .36rem 0;
  border-top: 1px solid rgba(255, 255, 255, .045);
}
.podium-row:first-of-type {border-top-color: rgba(255, 255, 255, .08);}
.podium-row .pos {
  font-family: var(--mono); width: 1.45rem; color: var(--label);
  font-weight: 700; font-size: .74rem;
}
.podium-row .name {
  flex: 1; font-weight: 600; font-size: .92rem; color: var(--texto);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.podium-row .pct {
  font-family: var(--display); color: var(--azul); font-weight: 800;
  font-size: 1.02rem; letter-spacing: -.02em; font-variant-numeric: tabular-nums;
}
.podium-row .pct-sub {
  font-family: var(--mono); color: var(--label); font-size: .68rem;
  font-variant-numeric: tabular-nums; white-space: nowrap;
}
.race-card .foot {
  margin-top: .5rem; padding-top: .45rem; border-top: 1px solid rgba(255,255,255,.06);
  font-size: .8rem; color: var(--muted);
}

/* Tarjeta del modo Domingo: tablero deportivo Telestrator */
.dom-card {
  background: linear-gradient(180deg, rgba(17,26,45,.75), rgba(11,17,30,.98));
  border: 1px solid var(--borde); border-radius: 1rem;
  padding: 1rem 1.12rem; margin-bottom: .75rem;
  box-shadow: var(--brillo-top), 0 10px 26px rgba(0, 0, 0, .34);
  animation: entrada .3s var(--snap) both;
  transition: border-color .16s ease, box-shadow .16s ease;
}
.dom-card:hover {border-color: rgba(255,255,255,.15); box-shadow: var(--brillo-top), 0 14px 30px rgba(0,0,0,.44);}
.dom-card.alta {border-left: 3.5px solid var(--verde);}
.dom-card.media {border-left: 3.5px solid var(--ambar);}
.dom-card.baja {border-left: 3.5px solid #3A4B6A;}
.dom-head {
  display: flex; justify-content: space-between; align-items: center;
  flex-wrap: wrap; gap: .4rem; margin-bottom: .55rem;
}
.dom-title {
  font-family: var(--display); font-size: 1.28rem; font-weight: 800;
  letter-spacing: -.02em; color: var(--texto);
}
.dom-meta {
  font-family: var(--mono); color: var(--label); font-size: .72rem;
  margin-left: .45rem; letter-spacing: .03em;
}
.dom-box {
  display: flex; flex-wrap: wrap; gap: .5rem 1.1rem; align-items: center;
  margin-top: .65rem; padding-top: .65rem; border-top: 1px solid rgba(255,255,255,.07);
  font-size: .82rem; color: var(--muted);
}
.dom-box b {
  font-family: var(--mono); font-size: .72rem; text-transform: uppercase;
  letter-spacing: .06em; color: var(--azul2);
}
.dom-pill {
  display: inline-block; background: var(--s3); color: var(--texto);
  border: 1px solid rgba(59,157,255,.32); border-radius: .45rem;
  padding: .14rem .52rem; font-weight: 700; font-size: .78rem;
  margin: .1rem .22rem .1rem 0;
}

/* Tarjeta de caballo (Carrera): alta densidad legible + barra precisa */
.horse-card {
  display: flex; gap: .82rem; align-items: center;
  background: linear-gradient(180deg, rgba(17,26,45,.68), rgba(11,17,30,.98));
  border: 1px solid var(--borde); border-radius: 1rem;
  padding: .78rem .95rem; margin-bottom: .25rem;
  box-shadow: var(--brillo-top), 0 6px 18px rgba(0, 0, 0, .28);
  animation: entrada .28s var(--snap) both;
  transition: transform .15s var(--snap), box-shadow .15s ease, border-color .15s ease;
}
.horse-card:hover {
  transform: translateY(-1px); border-color: rgba(255,255,255,.16);
  box-shadow: var(--brillo-top), 0 10px 26px rgba(0,0,0,.4);
}
.horse-card.value {
  border-color: rgba(16, 185, 129, .55);
  background: linear-gradient(155deg, rgba(16,185,129,.12), rgba(11,17,30,.98) 55%);
  box-shadow: inset 0 1px 0 rgba(110,231,183,.2), 0 0 24px -8px rgba(16,185,129,.45);
}
.horse-card .body {flex: 1; min-width: 0;}
.horse-card .name {
  font-family: var(--sans); font-weight: 700; font-size: 1.02rem;
  letter-spacing: -.01em; color: var(--texto);
}
.horse-card .meta {
  font-family: var(--mono); color: var(--label); font-size: .72rem;
  margin: .18rem 0 .44rem; letter-spacing: .01em;
}
.bar {
  background: rgba(255, 255, 255, .06); border-radius: 999px;
  height: .42rem; overflow: hidden;
}
.bar > span {
  display: block; height: 100%; border-radius: 999px;
  background: linear-gradient(90deg, #1E6FD9, #3B9DFF 70%, #8FCBFF);
  box-shadow: 0 0 10px rgba(59, 157, 255, .55);
}
.horse-card.value .bar > span {
  background: linear-gradient(90deg, #059669, #10B981 70%, #6EE7B7);
  box-shadow: 0 0 10px rgba(16, 185, 129, .55);
}
.horse-card .prob {text-align: right; min-width: 4.8rem; font-variant-numeric: tabular-nums;}
.horse-card .prob .big {
  font-family: var(--display); font-size: 1.5rem; color: var(--azul);
  font-weight: 800; letter-spacing: -.03em; line-height: 1;
}
.horse-card.value .prob .big {color: #34D399;}
.horse-card .prob .small {
  font-family: var(--mono); font-size: .66rem; color: var(--label);
  margin-top: .2rem; text-transform: uppercase; letter-spacing: .03em;
}
.rank {
  font-family: var(--mono); color: var(--label); font-weight: 700;
  font-size: .76rem; width: 1.5rem; text-align: center;
  font-variant-numeric: tabular-nums;
}
.live-dot {
  display: inline-block; width: .58rem; height: .58rem; border-radius: 50%;
  background: var(--rojo); margin-right: .45rem; animation: pulse 1.4s infinite;
}

/* Métricas nativas de Streamlit armonizadas con Dark Tech Keynote */
div[data-testid="stMetric"] {
  background: linear-gradient(180deg, rgba(17,26,45,.82), rgba(11,17,30,.98));
  border: 1px solid var(--borde) !important; box-shadow: var(--brillo-top);
  border-radius: .95rem; padding: .82rem 1rem !important;
  animation: entrada .26s var(--snap) both;
}
div[data-testid="stMetricLabel"] p {
  font-family: var(--mono) !important; font-size: .7rem !important;
  text-transform: uppercase !important; letter-spacing: .08em !important;
  color: var(--label) !important;
}
div[data-testid="stMetricValue"] {
  color: var(--texto); font-family: var(--display); font-weight: 800;
  letter-spacing: -.03em; font-variant-numeric: tabular-nums;
}
div[data-testid="stChatMessage"] {animation: entrada .26s var(--snap) both;}
div[data-testid="stExpander"] {
  background: rgba(11, 17, 30, .72); border: 1px solid var(--borde) !important;
  border-radius: .9rem !important;
}

/* Tira de animalitos */
.an-tira {display: flex; gap: .48rem; margin: .45rem 0 .95rem;
  overflow-x: auto; padding-bottom: .3rem; scrollbar-width: thin;}
.an-item {
  flex: 1 1 0; min-width: 3.1rem;
  background: linear-gradient(180deg, rgba(17,26,45,.75), rgba(11,17,30,.98));
  border: 1px solid var(--borde); box-shadow: var(--brillo-top);
  border-radius: .85rem; padding: .55rem .35rem; text-align: center;
  animation: entrada .28s var(--snap) both;
  transition: transform .15s var(--snap), border-color .15s ease;
}
.an-item:hover {transform: translateY(-2px); border-color: rgba(255,255,255,.18);}
.an-item.top {border-color: var(--borde-hi); box-shadow: var(--brillo-top), 0 0 18px -4px rgba(59,157,255,.35);}
.an-img {width: 2.45rem; height: 2.45rem; object-fit: contain; margin: 0 auto;
  display: block; filter: drop-shadow(0 4px 8px rgba(0,0,0,.55));}
.an-num {
  display: flex; align-items: center; justify-content: center;
  font-family: var(--display); font-weight: 800; font-size: 1.05rem; color: var(--azul);
  background: rgba(59,157,255,.12); border-radius: 50%; border: 1px solid var(--borde);
}
.an-nom {font-size: .7rem; font-weight: 600; color: var(--texto);
  margin-top: .32rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.an-vez {font-family: var(--mono); font-size: .6rem; color: var(--label);}
.an-prob {
  font-family: var(--display); font-size: .78rem; font-weight: 800;
  color: var(--azul2); font-variant-numeric: tabular-nums;
}

/* Sorteos de hoy */
.an-hoy {display: grid; grid-template-columns: repeat(auto-fill, minmax(5.3rem, 1fr));
  gap: .48rem; margin: .45rem 0 .95rem;}
.an-hoy .an-item {min-width: 0; position: relative;}
.an-hoy .an-item.ok {border-color: var(--borde-hi); background: rgba(59,157,255,.12);}
.an-hoy .an-item.ok-hora {
  border-color: rgba(16,185,129,.6);
  box-shadow: var(--brillo-top), 0 0 18px -4px rgba(16,185,129,.42);
}
.an-hora {font-family: var(--mono); font-size: .6rem; color: var(--label); font-weight: 700;}
.an-marca {font-family: var(--mono); font-size: .56rem; font-weight: 700; color: var(--azul2);
  letter-spacing: .04em; min-height: .8rem;}
.an-hoy .an-item.ok-hora .an-marca {color: #6EE7B7;}
.an-hoy .an-item.pend {opacity: .42; border-style: dashed;}

/* Pronóstico por hora */
.an-horas {display: flex; flex-direction: column; gap: .32rem; margin: .45rem 0 .95rem;}
.an-fila {
  display: flex; align-items: center; gap: .55rem; background: var(--s1);
  border: 1px solid var(--borde); border-radius: .72rem; padding: .38rem .68rem;
}
.an-fila .an-hora {width: 4.5rem; flex-shrink: 0; font-size: .72rem; color: var(--texto);}
.an-mini {display: flex; align-items: center; gap: .32rem; flex: 1 1 0; min-width: 0;
  font-size: .74rem;}
.an-mini .an-img {width: 1.65rem; height: 1.65rem; margin: 0; flex-shrink: 0;}
.an-mini .an-num {font-size: .7rem;}
.an-mini span {white-space: nowrap; overflow: hidden; text-overflow: ellipsis;}
.an-mini b {font-family: var(--mono); color: var(--azul2); font-weight: 700;}

/* Tarjeta de caballo + botón "Ficha" en la misma fila */
div[data-testid="stHorizontalBlock"]:has(.horse-card):not(:has(div[data-testid="stHorizontalBlock"])) {
  flex-wrap: nowrap !important; gap: .45rem;}
div[data-testid="stHorizontalBlock"]:has(.horse-card):not(:has(div[data-testid="stHorizontalBlock"]))
  > div[data-testid="stColumn"] {min-width: 0 !important;}
div[data-testid="stHorizontalBlock"]:has(.horse-card):not(:has(div[data-testid="stHorizontalBlock"]))
  > div[data-testid="stColumn"]:last-child {flex: 0 0 auto !important; width: auto !important;}

@media (max-width: 768px) {
  .tiles {grid-template-columns: 1fr 1fr; gap: .5rem;}
  .block-container {padding: .6rem .7rem 3rem;}
  .hero {padding: 1rem 1.05rem;}
  .hero .sub {font-size: .88rem;}
  .horse-card {padding: .62rem .68rem; gap: .55rem;}
  .horse-card .name {font-size: .95rem;}
  .horse-card .meta {font-size: .68rem;}
  .horse-card .prob {min-width: 3.8rem;}
  .horse-card .prob .big {font-size: 1.24rem;}
  .saddle {width: 2.05rem; height: 2.05rem; font-size: .95rem;}
  .rank {display: none;}
  div[data-testid="stHorizontalBlock"]:has(.horse-card) button {padding: .3rem .6rem;}
  button[data-baseweb="tab"] {padding: .42rem .62rem !important; font-size: .84rem !important;}
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {animation: none !important; transition: none !important;}
}
</style>
"""


_MOVIL_RE = re.compile(
    r"Mobi|Android|iPhone|iPod|Windows Phone|IEMobile|Opera Mini|BlackBerry", re.I
)


def es_movil(user_agent: str | None) -> bool:
    """``True`` si el navegador es de un teléfono (según su User-Agent).

    Las tabletas Android sin "Mobile" y los iPad (que se presentan como
    Mac) reciben la vista de PC, que aprovecha su pantalla.
    """
    ua = user_agent or ""
    if "Android" in ua and "Mobile" not in ua:
        return False
    return bool(_MOVIL_RE.search(ua))


CSS_MOVIL = """
<style>
/* Sin barra de Streamlit ni menú lateral ni sellos de la plataforma. */
header[data-testid="stHeader"], div[data-testid="stToolbar"],
div[data-testid="stSidebarCollapsedControl"], section[data-testid="stSidebar"],
div[data-testid="stDecoration"], div[data-testid="stStatusWidget"],
div[data-testid="stManageAppButton"], div[data-testid="stAppDeployButton"],
div[data-testid="stDeployButton"], div[data-testid="stAppViewerBadge"],
#stDecoration, #manage-app-button,
.stAppDeployButton, [class*="viewerBadge"], [class*="deployButton"],
a[href*="share.streamlit.io"][class*="badge"],
a[href*="share.streamlit.io"][data-testid] {display: none !important;}
.block-container {padding: .6rem .75rem 5.6rem !important; max-width: 100% !important;}
.stMainBlockContainer {padding-top: .6rem !important;}

/* Botón ☰ fijo arriba a la izquierda: abre/cierra el menú completo. */
.st-key-m_hamb {position: fixed; left: .45rem; top: .45rem; z-index: 1003;}
.st-key-m_hamb button {width: 2.9rem; height: 2.9rem; border-radius: .8rem;
  background: rgba(11,20,36,.94) !important; border: 1px solid #1E2C47 !important;
  padding: 0 !important; box-shadow: 0 4px 14px rgba(0,0,0,.45);
  backdrop-filter: blur(10px); transition: transform .1s ease, border-color .15s ease;}
.st-key-m_hamb button:active {transform: scale(.88); border-color: #3B9DFF !important;}
.st-key-m_hamb button p {font-size: 1.4rem !important; margin: 0 !important;
  color: #3B9DFF !important;}

/* Barra superior */
.m-top {display: flex; align-items: center; gap: .65rem;
  margin: .1rem 0 .6rem 3.45rem; animation: entrada .26s var(--snap) both;}
.m-logo {
  width: 2.3rem; height: 2.3rem; border-radius: .65rem; display: flex;
  align-items: center; justify-content: center; font-family: var(--display);
  font-weight: 800; letter-spacing: -.04em;
  background: linear-gradient(145deg, #56AEFF, #1E6FD9); color: #04101F; flex-shrink: 0;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.4), 0 6px 18px -4px rgba(59,157,255,.55);
}
.m-top .t {font-family: var(--display); font-weight: 800; font-size: 1.08rem;
  letter-spacing: -.02em; line-height: 1.1; color: var(--texto);}
.m-top .s {font-family: var(--mono); color: var(--label); font-size: .68rem;
  letter-spacing: .04em; text-transform: uppercase; line-height: 1.3;}

/* Hero compacto */
.hero {padding: .95rem 1rem !important; margin-bottom: .75rem !important; border-radius: 1rem !important;}
.hero h1 {font-size: 1.44rem !important; margin: .12rem 0 0 !important;}
.hero .sub {font-size: .86rem !important; margin-bottom: .45rem !important;}

/* Mosaico 2x2 de indicadores en móvil */
.tiles {grid-template-columns: 1fr 1fr !important; gap: .5rem !important; margin-bottom: .85rem !important;}
.tile {padding: .6rem .78rem !important;}
.m-h {
  font-family: var(--display); font-size: 1.12rem; font-weight: 800;
  letter-spacing: -.02em; margin: .7rem 0 .42rem; color: var(--texto);
}

/* Cambio rápido de reunión en 1 toque */
.st-key-m_jornadas [data-testid="stHorizontalBlock"] {
  flex-wrap: nowrap !important; overflow-x: auto; gap: .4rem !important;
  scrollbar-width: none; padding-bottom: .2rem;
}
.st-key-m_jornadas [data-testid="stHorizontalBlock"]::-webkit-scrollbar {display: none;}
.st-key-m_jornadas [data-testid="stColumn"] {min-width: 0 !important; flex: 1 0 auto !important;}
.st-key-m_jornadas button {min-height: 2.55rem !important; border-radius: .75rem !important;
  padding: .35rem .7rem !important; font-size: .84rem !important;}

/* Efecto de presión táctil en todos los controles móviles */
.st-key-m_lista button, .st-key-m_nav button, .st-key-m_bar button,
.st-key-m_pills button, div[class*="st-key-m_ficha_"] button {
  transition: transform .1s ease, border-color .15s ease, box-shadow .15s ease !important;
}

/* Lista de carreras: botones grandes de ancho completo (mín 52px) */
.st-key-m_lista button {width: 100%; justify-content: flex-start !important; text-align: left;
  background: #0E1626 !important; border: 1px solid #1E2C47 !important; border-radius: .95rem !important;
  padding: .75rem .9rem !important; min-height: 3.3rem; animation: entrada .3s ease both;}
.st-key-m_lista button:active {transform: scale(.98); border-color: #3B9DFF !important;
  box-shadow: 0 0 0 3px rgba(59,155,255,.25) !important;}
.st-key-m_lista button p {font-size: .94rem; white-space: normal; text-align: left; line-height: 1.3;}
.st-key-m_lista [data-testid="stVerticalBlock"] {gap: .45rem !important;}

/* Botones de carrera 1..13 deslizables en una sola fila */
.st-key-m_pills [data-testid="stButtonGroup"] > div {flex-wrap: nowrap !important; overflow-x: auto;
  scrollbar-width: none; padding-bottom: .25rem;}
.st-key-m_pills [data-testid="stButtonGroup"] > div::-webkit-scrollbar {display: none;}
.st-key-m_pills button {flex-shrink: 0; min-width: 2.75rem; min-height: 2.55rem;}
.st-key-m_pills button:active {transform: scale(.92);}

/* Tarjetas de caballo + botón táctil "Ver ficha" cómodo (mín 42px) */
.horse-card {margin-bottom: .2rem !important;}
.horse-card .rank {display: none;}
div[class*="st-key-m_ficha_"] {margin-top: -.1rem; margin-bottom: .55rem; display: flex; justify-content: flex-end;}
div[class*="st-key-m_ficha_"] button {padding: .42rem .95rem !important; min-height: 2.65rem !important;
  font-size: .86rem !important; font-weight: 700 !important; color: #8FCBFF !important;
  background: rgba(59,155,255,.13) !important; border: 1px solid #2E4A75 !important;
  border-radius: .78rem !important; width: 100% !important;}
div[class*="st-key-m_ficha_"] button:active {transform: scale(.97);}

/* Indicadores de Streamlit más compactos (Laboratorio) */
div[data-testid="stMetric"] {padding: .5rem .7rem !important;}
div[data-testid="stMetricValue"] {font-size: 1.5rem !important;}

/* Barra inferior fija al alcance del pulgar (estilo app nativa) */
.st-key-m_bar {
  position: fixed; left: 0; right: 0; bottom: 0; z-index: 999;
  background: rgba(7,13,25,.96); border-top: 1px solid #1E2C47;
  padding: .28rem .35rem calc(.32rem + env(safe-area-inset-bottom));
  box-shadow: 0 -8px 26px rgba(0,0,0,.6); backdrop-filter: blur(14px);
}
.st-key-m_bar [data-testid="stHorizontalBlock"] {
  flex-wrap: nowrap !important; gap: .2rem !important; align-items: stretch !important;
}
.st-key-m_bar [data-testid="stColumn"] {
  flex: 1 1 0 !important; min-width: 0 !important; width: auto !important;
}
.st-key-m_bar button {
  width: 100% !important; min-height: 3.15rem !important;
  padding: .2rem .1rem !important; border-radius: .72rem !important;
  background: transparent !important; border: 1px solid transparent !important;
  color: #9FB0C7 !important;
}
.st-key-m_bar button:active {transform: scale(.92);}
.st-key-m_bar button p {
  font-size: .72rem !important; font-weight: 700 !important; margin: 0 !important;
  line-height: 1.2 !important; white-space: pre-line !important; text-align: center !important;
}
.st-key-m_bar button[kind="primary"] {
  background: rgba(59,155,255,.2) !important;
  border-color: rgba(59,155,255,.55) !important;
  color: #F2F6FC !important;
  box-shadow: 0 0 14px -4px rgba(59,155,255,.55) !important;
}

/* Menú lateral desplegable (☰): encima de la barra inferior */
.st-key-m_nav {position: fixed; left: 0; top: 0; bottom: 0; z-index: 1002;
  width: 12.6rem; background: rgba(7,13,25,.98); border-right: 1px solid #1E2C47;
  padding: 3.8rem .55rem 1rem; box-shadow: 12px 0 32px rgba(0,0,0,.78);
  overflow-y: auto; animation: cajon .18s ease-out;}
.st-key-m_nav > div, .st-key-m_nav [data-testid="stVerticalBlock"] {height: auto;}
.st-key-m_nav [data-testid="stVerticalBlock"] {justify-content: flex-start;
  gap: .3rem !important;}
.st-key-m_nav button {width: 100%; min-height: 2.85rem !important;
  justify-content: flex-start !important; text-align: left !important;
  border-radius: .72rem !important; background: transparent !important;
  border: 1px solid transparent !important; padding: .3rem .75rem !important;}
.st-key-m_nav button:active {transform: scale(.96);}
.st-key-m_nav button p {font-size: .95rem !important; font-weight: 600 !important;
  margin: 0 !important; line-height: 1.25 !important;}
.st-key-m_nav button[kind="primary"] {
  background: rgba(59, 155, 255, .22) !important;
  border: 1px solid #3B9DFF !important;
  box-shadow: 0 0 16px -4px rgba(59,155,255,.5) !important;}

/* Campo del chat flotando limpiamente encima de la barra inferior */
div[data-testid="stBottomBlockContainer"] {
  bottom: 4.15rem !important; padding: 0 .65rem !important;
}
div[data-testid="stBottomBlockContainer"] > div {background: transparent !important;
  border-top: none !important;}
</style>
"""


def tiles(items: list[tuple[str, Any, str | None]]) -> str:
    """Mosaico de indicadores: ``[(etiqueta, valor, detalle)]``."""
    celdas = "".join(
        f'<div class="tile"><div class="l">{escape(str(l))}</div><div class="v">{escape(str(v))}</div>'
        + (f'<div class="x">{escape(str(x))}</div>' if x else "")
        + "</div>"
        for l, v, x in items
    )
    return f'<div class="tiles">{celdas}</div>'


def tira_animalitos(items: list[dict[str, Any]]) -> str:
    """Fila única con los animalitos más probables (dibujo + frecuencia).

    ``items`` son filas de ``animalitos.tabla_dia`` más la clave opcional
    ``imagen`` (URL del dibujo; si falta se muestra el número en un círculo).
    """
    celdas = ""
    for i, f in enumerate(items):
        veces = f"{f['veces']}x de {f['sorteos']}" if f.get("sorteos") else "—"
        celdas += (
            f'<div class="an-item{" top" if i == 0 else ""}">{_figura_animal(f)}'
            f'<div class="an-nom">{escape(str(f["numero"]))} {escape(str(f["nombre"]))}</div>'
            f'<div class="an-vez">{escape(veces)}</div>'
            f'<div class="an-prob">{pct(f.get("prob"))}</div></div>'
        )
    return f'<div class="an-tira">{celdas}</div>'


def _figura_animal(f: dict[str, Any]) -> str:
    img = str(f.get("imagen") or "").strip()
    if img.startswith(("https://", "http://")):
        return (
            f'<img class="an-img" src="{escape(img)}" '
            f'alt="{escape(str(f["nombre"]))}" loading="lazy"/>'
        )
    return f'<div class="an-img an-num">{escape(str(f["numero"]))}</div>'


def resultados_hoy(filas: list[dict[str, Any]], pendientes: list[str] | None = None) -> str:
    """Sorteos de hoy (filas de ``animalitos.aciertos``) + horas pendientes.

    Se resalta el animalito que estaba en el top del día (``ok``) y más
    aún si estaba en el top de su hora (``ok-hora``).
    """
    celdas = ""
    for f in filas:
        clase = " ok-hora" if f.get("en_top_hora") else (" ok" if f.get("en_top_dia") else "")
        marca = "TOP HORA" if f.get("en_top_hora") else ("TOP DÍA" if f.get("en_top_dia") else "")
        celdas += (
            f'<div class="an-item{clase}"><div class="an-hora">{escape(str(f.get("hora") or ""))}</div>'
            f"{_figura_animal(f)}"
            f'<div class="an-nom">{escape(str(f["numero"]))} {escape(str(f["nombre"]))}</div>'
            f'<div class="an-marca">{marca}</div></div>'
        )
    for hora in pendientes or []:
        celdas += (
            f'<div class="an-item pend"><div class="an-hora">{escape(hora)}</div>'
            '<div class="an-img an-num">?</div><div class="an-nom">Pendiente</div>'
            '<div class="an-marca"></div></div>'
        )
    return f'<div class="an-hoy">{celdas}</div>'


def pronostico_horas(horas: list[dict[str, Any]], mapa: dict[str, dict[str, str]]) -> str:
    """Filas de ``animalitos.pronostico_horas``: hora + sus animalitos top."""
    filas = ""
    for h in horas:
        minis = "".join(
            '<div class="an-mini">'
            + _figura_animal({**f, "imagen": (mapa.get(f["numero"]) or {}).get("imagen")})
            + f'<span>{escape(str(f["numero"]))} {escape(str(f["nombre"]))} '
            f'<b>{f["veces"]}/{f["sorteos"]}</b></span></div>'
            for f in h["top"]
        ) or '<div class="an-mini"><span>Sin datos</span></div>'
        filas += f'<div class="an-fila"><div class="an-hora">{escape(h["hora"])}</div>{minis}</div>'
    return f'<div class="an-horas">{filas}</div>'


def barra_superior(titulo: str, subtitulo: str) -> str:
    return (
        f'<div class="m-top"><div class="m-logo">SH</div><div><div class="t">{escape(titulo)}</div>'
        f'<div class="s">{escape(subtitulo)}</div></div></div>'
    )


def formato_distancia(distancia: Any) -> str:
    """Formatea distancias en metros o con unidad propia (p. ej. ``5 1/2 F``)."""
    if distancia is None or distancia == "":
        return ""
    if isinstance(distancia, (int, float)):
        return f"{distancia:g} m"
    texto = str(distancia).strip()
    if not texto:
        return ""
    if re.fullmatch(r"\d+(?:[.,]\d+)?", texto):
        return f"{texto} m"
    return texto


def formato_peso(peso: Any, es_lbs: bool = False) -> str | None:
    """Formatea el peso del ejemplar con su unidad real (``kg`` o ``lbs``)."""
    if peso is None or peso == "":
        return None
    unidad = "lbs" if es_lbs else "kg"
    try:
        return f"{float(peso):g} {unidad}"
    except (TypeError, ValueError):
        return f"{peso} {unidad}"


def fecha_larga(d: date) -> str:
    """``domingo 8 de noviembre de 2026``."""
    return f"{DIAS_LARGOS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def pct(valor: float | None) -> str:
    return "-" if valor is None else f"{valor:.0%}" if valor >= 0.095 else f"{valor:.1%}"


def chip(texto: str, tipo: str = "info") -> str:
    """Etiqueta de color. Tipos: por_correr, finalizada, en_curso, value, acierto, info."""
    return f'<span class="chip chip-{escape(tipo)}">{escape(str(texto))}</span>'


def saddle(numero: Any, pequeno: bool = False) -> str:
    """Número de programa con el color estándar de su mantilla."""
    try:
        n = int(numero)
    except (TypeError, ValueError):
        n = None
    fondo, texto = MANTILLAS.get(n, ("#2A5A44", "#F2EBD9"))
    clase = "saddle sm" if pequeno else "saddle"
    etiqueta = escape(str(numero)) if numero is not None else "-"
    return f'<span class="{clase}" style="background:{fondo};color:{texto}">{etiqueta}</span>'


def hero(kicker: str, titulo: str, subtitulo: str, chips: list[str] | None = None) -> str:
    """Cabecera principal de la reunión."""
    return (
        f'<div class="hero"><div class="kicker">{escape(kicker)}</div>'
        f"<h1>{escape(titulo)}</h1><div class=\"sub\">{escape(subtitulo)}</div>"
        f"{''.join(chips or [])}</div>"
    )


def race_card(
    numero: Any,
    distancia: Any,
    estado: str | None,
    podio: list[dict[str, Any]],
    ganador: str | None = None,
    value_bets: list[str] | None = None,
    subtitulo: str | None = None,
) -> str:
    """Tarjeta resumen de una carrera con el podio del modelo.

    ``podio`` son filas de ``analisis.analizar_carrera`` (las 3 primeras).
    """
    chips = [chip(estado.replace("_", " ").capitalize(), estado)] if estado else []
    if value_bets:
        chips.append(chip(f"{len(value_bets)} value bet", "value"))
    if ganador and podio and podio[0]["Caballo"] == ganador:
        chips.append(chip("Acierto 1er pick", "acierto"))
    filas = "".join(
        f'<div class="podium-row"><span class="pos">{i}°</span>'
        f'{saddle(f.get("N°"), pequeno=True)}'
        f'<span class="name">{escape(str(f["Caballo"]))}</span>'
        f'<span class="pct">{pct(f["Prob. modelo"])}</span></div>'
        for i, f in enumerate(podio[:3], start=1)
    )
    pie = f'<div class="foot">Ganó: <b>{escape(ganador)}</b></div>' if ganador else ""
    dist = formato_distancia(distancia)
    sub_html = f'<div class="sub">{escape(subtitulo)}</div>' if subtitulo else ""
    return (
        f'<div class="race-card"><div class="head"><span class="num">Carrera {escape(str(numero))}</span>'
        f'<span class="dist">{escape(dist)}</span></div>{sub_html}{"".join(chips)}{filas}{pie}</div>'
    )


def domingo_card(pron: dict[str, Any]) -> str:
    """Tarjeta del modo Domingo: top 3 con mantillas, confianza, 5y6 y exacta."""
    conf = str(pron.get("confianza") or "Baja")
    conf_cls = conf.lower() if conf.lower() in {"alta", "media", "baja"} else "baja"
    estado_txt = (pron.get("estado") or "").replace("_", " ").capitalize()
    dist_txt = formato_distancia(pron.get("dist"))
    meta_partes = [p for p in (dist_txt, pron.get("surface"), pron.get("post_time"), estado_txt) if p]
    meta_html = f'<span class="dom-meta">· {escape(" · ".join(meta_partes))}</span>' if meta_partes else ""

    filas = "".join(
        f'<div class="podium-row"><span class="pos">{i}°</span>'
        f'{saddle(f.get("N°"), pequeno=True)}'
        f'<span class="name">{escape(str(f["Caballo"]))}</span>'
        f'<span class="pct">{pct(f["Prob. modelo"])}</span>'
        f'<span class="pct-sub">top-3 {pct(f.get("Prob. top3"))}</span></div>'
        for i, f in enumerate(pron.get("top3") or [], start=1)
    )
    combo = pron.get("combo_5y6") or {}
    cob = combo.get("cobertura")
    cob_txt = f" ({cob:.0%} cob.)" if isinstance(cob, (int, float)) else ""
    pills_5y6 = "".join(
        f'<span class="dom-pill">{escape(str(n))}</span>'
        for n in (pron.get("combo_nombres") or [])
    )
    exactas = pron.get("exactas") or []
    exacta_html = ""
    if exactas:
        ex = exactas[0]
        exacta_html = (
            f'<div><b>Exacta:</b> {escape(str(ex["1°"]))} → '
            f'{escape(str(ex["2°"]))} ({pct(ex["Prob."])})</div>'
        )
    return (
        f'<div class="dom-card {conf_cls}">'
        f'<div class="dom-head"><div><span class="dom-title">'
        f'Carrera {escape(str(pron.get("numero")))}</span>{meta_html}</div>'
        f'{chip(f"Confianza {conf}", conf_cls)}</div>'
        f'{filas}'
        f'<div class="dom-box">'
        f'<div><b>5y6{escape(cob_txt)}:</b> {pills_5y6}</div>'
        f'{exacta_html}'
        f'</div></div>'
    )


def horse_card(fila: dict[str, Any], rango: int, prob_max: float, extra: dict[str, Any]) -> str:
    """Tarjeta de un caballo: mantilla, datos, barra y probabilidad.

    ``fila`` viene de ``analisis.analizar_carrera``; ``extra`` es el
    registro original (kilos/libras, etc.).
    """
    prob = fila["Prob. modelo"]
    ancho = 100 * prob / prob_max if prob_max else 0
    chips = []
    if fila.get("Value bet"):
        chips.append(chip(f"Value bet {fila['Edge']:+.0%}", "value"))
    if fila.get("Llegada"):
        tipo = "acierto" if fila["Llegada"] == 1 else "finalizada"
        chips.append(chip(f"Llegó {int(fila['Llegada'])}°", tipo))
    if extra.get("morning_line_favorite"):
        chips.append(chip("Fav. M/L", "info"))
    peso_txt = formato_peso(extra.get("weight"), bool(extra.get("weight_lbs")))
    cuota_txt = f"Cuota {fila['Cuota']:.2f}" if fila.get("Cuota") else None
    meta = " · ".join(
        str(p)
        for p in (
            fila.get("Jinete"),
            peso_txt,
            f"Récord {fila['Récord']}" if fila.get("Récord") else None,
            cuota_txt,
        )
        if p
    )
    if fila.get("Prob. mercado") is not None:
        extra_kelly = (
            f" · K {fila['Kelly']:.0%}"
            if fila.get("Kelly") and fila["Kelly"] >= 0.01
            else ""
        )
        mercado = f'<div class="small">Mercado {pct(fila["Prob. mercado"])}{extra_kelly}</div>'
    else:
        mercado = '<div class="small">modelo</div>'
    clase = "horse-card value" if fila.get("Value bet") else "horse-card"
    return (
        f'<div class="{clase}"><span class="rank">{rango}</span>{saddle(fila.get("N°"))}'
        f'<div class="body"><div class="name">{escape(str(fila["Caballo"]))} {"".join(chips)}</div>'
        f'<div class="meta">{escape(meta)}</div>'
        f'<div class="bar"><span style="width:{ancho:.1f}%"></span></div></div>'
        f'<div class="prob"><div class="big">{pct(prob)}</div>{mercado}</div></div>'
    )


def _estilizar_chart(chart: alt.Chart) -> alt.Chart:
    """Armoniza gráficos Altair con el tema Dark Tech Keynote (sin recuadro)."""
    return (
        chart.configure(background="transparent", font="Inter, sans-serif")
        .configure_view(strokeWidth=0)
        .configure_axis(
            gridColor="rgba(255,255,255,0.06)",
            domainColor="rgba(255,255,255,0.12)",
            tickColor="rgba(255,255,255,0.12)",
            labelColor="#9BB0CC",
            titleColor="#6D82A3",
            labelFontSize=11,
            titleFontSize=11,
        )
        .configure_legend(labelColor="#CBD8EB", titleColor="#9BB0CC")
    )


def grafico_probabilidades(filas: list[dict[str, Any]]) -> alt.Chart:
    """Barras horizontales: probabilidad del modelo (y del mercado si hay)."""
    datos = []
    for f in filas:
        datos.append({"Caballo": f["Caballo"], "Fuente": "Modelo", "Prob": f["Prob. modelo"]})
        if f.get("Prob. mercado") is not None:
            datos.append({"Caballo": f["Caballo"], "Fuente": "Mercado", "Prob": f["Prob. mercado"]})
    df = pd.DataFrame(datos)
    orden = [f["Caballo"] for f in filas]
    hay_mercado = (df["Fuente"] == "Mercado").any()
    base = alt.Chart(df).encode(
        y=alt.Y("Caballo:N", sort=orden, title=None),
        x=alt.X("Prob:Q", axis=alt.Axis(format="%"), title="Probabilidad de ganar"),
        tooltip=["Caballo", "Fuente", alt.Tooltip("Prob:Q", format=".1%")],
    )
    if hay_mercado:
        barras = base.mark_bar(cornerRadiusEnd=4).encode(
            color=alt.Color(
                "Fuente:N",
                scale=alt.Scale(domain=["Modelo", "Mercado"], range=[AZUL, AZUL_SUAVE]),
                legend=alt.Legend(orient="top", title=None),
            ),
            yOffset="Fuente:N",
        )
    else:
        barras = base.mark_bar(cornerRadiusEnd=4, color=AZUL)
    return _estilizar_chart(barras.properties(height=max(160, 34 * len(filas))))


def grafico_calibracion(tabla: list[dict[str, Any]]) -> alt.Chart:
    """Barras: frecuencia real de victoria por tramo vs. línea de la prob. del modelo."""
    df = pd.DataFrame(tabla)
    base = alt.Chart(df).encode(
        x=alt.X("Tramo:N", sort=None, title="Probabilidad que dio el modelo"),
        tooltip=[
            "Tramo", alt.Tooltip("Prob. modelo:Q", format=".1%"),
            alt.Tooltip("Ganó de verdad:Q", format=".1%"), "Caballos",
        ],
    )
    barras = base.mark_bar(color=AZUL_SUAVE, cornerRadiusEnd=4).encode(
        y=alt.Y("Ganó de verdad:Q", axis=alt.Axis(format="%"), title="Ganó de verdad"),
    )
    linea = base.mark_line(color=AZUL, strokeWidth=3, point=True).encode(y="Prob. modelo:Q")
    return _estilizar_chart((barras + linea).properties(height=260))


def grafico_pesos(pesos: dict[str, float]) -> alt.Chart:
    """Peso de cada factor en el modelo (azul = a favor, rojo = en contra)."""
    df = pd.DataFrame({"Factor": list(pesos), "Peso": list(pesos.values())})
    chart = alt.Chart(df).mark_bar(cornerRadiusEnd=4).encode(
        y=alt.Y("Factor:N", sort="-x", title=None),
        x=alt.X("Peso:Q", title="Peso (más largo = más importante)"),
        color=alt.condition(alt.datum.Peso >= 0, alt.value(AZUL), alt.value(ROJO)),
        tooltip=["Factor", alt.Tooltip("Peso:Q", format=".2f")],
    ).properties(height=260)
    return _estilizar_chart(chart)


def grafico_forma(historial: list[dict[str, Any]]) -> alt.Chart | None:
    """Línea de llegadas en las últimas actuaciones (1° arriba)."""
    puntos = [
        {"Fecha": h["Fecha"], "Llegada": h["Llegada"], "Ganador": h.get("Ganador")}
        for h in historial
        if h.get("Fecha") and h.get("Llegada")
    ]
    if len(puntos) < 2:
        return None
    df = pd.DataFrame(puntos)
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    peor = int(df["Llegada"].max())
    base = alt.Chart(df).encode(
        x=alt.X("Fecha:T", title=None, axis=alt.Axis(format="%d/%m")),
        y=alt.Y(
            "Llegada:Q",
            scale=alt.Scale(reverse=True, domain=[1, max(peor, 4)]),
            title="Llegada",
            axis=alt.Axis(tickMinStep=1),
        ),
        tooltip=[alt.Tooltip("Fecha:T", format="%d/%m/%Y"), "Llegada", "Ganador"],
    )
    linea = base.mark_line(color=AZUL_SUAVE, strokeWidth=3)
    puntos_chart = base.mark_circle(size=120, color=AZUL)
    return _estilizar_chart((linea + puntos_chart).properties(height=220))


def grafico_aportes(aportes: list[tuple[str, float]]) -> alt.Chart | None:
    """Barras horizontales de factores a favor (+) y en contra (-) de un caballo."""
    if not aportes:
        return None
    df = pd.DataFrame([{"Factor": n, "Aporte": v} for n, v in aportes[:8]])
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4)
        .encode(
            y=alt.Y("Factor:N", sort="-x", title=None),
            x=alt.X("Aporte:Q", title="Impacto en la fuerza del modelo"),
            color=alt.condition(
                alt.datum.Aporte >= 0, alt.value(VERDE), alt.value(ROJO)
            ),
            tooltip=["Factor", alt.Tooltip("Aporte:Q", format="+.2f")],
        )
        .properties(height=max(140, 26 * len(df)))
    )
    return _estilizar_chart(chart)


def grafico_animalitos(
    tabla: list[dict[str, Any]], top: int = 12
) -> alt.Chart | None:
    """Top animalitos por frecuencia estimada vs. línea de azar teórico (1/N)."""
    candidatos = [f for f in tabla if f.get("sorteos")][:top]
    if not candidatos:
        return None
    df = pd.DataFrame(
        [
            {
                "Animalito": f"{f['numero']} {f['nombre']}",
                "Prob": f["prob"],
                "Teórica": f["prob_teorica"],
                "Veces": f["veces"],
            }
            for f in candidatos
        ]
    )
    orden = list(df["Animalito"])
    barras = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4, color=AZUL)
        .encode(
            y=alt.Y("Animalito:N", sort=orden, title=None),
            x=alt.X("Prob:Q", axis=alt.Axis(format="%"), title="Prob. estimada vs. azar"),
            tooltip=[
                "Animalito",
                "Veces",
                alt.Tooltip("Prob:Q", format=".1%", title="Estimada"),
                alt.Tooltip("Teórica:Q", format=".1%", title="Azar (1/N)"),
            ],
        )
    )
    regla = (
        alt.Chart(df.head(1))
        .mark_rule(color=AMBAR, strokeDash=[5, 4], strokeWidth=2)
        .encode(x="Teórica:Q")
    )
    return _estilizar_chart((barras + regla).properties(height=max(180, 26 * len(df))))


def grafico_evolucion_lab(reuniones: list[dict[str, Any]]) -> alt.Chart | None:
    """Efectividad acumulada del 1er pick a lo largo de las reuniones evaluadas."""
    if len(reuniones) < 2:
        return None
    carr_acum = n1_acum = a1_acum = 0
    filas = []
    for r in reuniones:
        c = r.get("Carreras") or 0
        if not c:
            continue
        carr_acum += c
        n1_acum += r.get("Nuevo 1er") or 0
        a1_acum += r.get("Actual 1er") or 0
        fecha = r["Fecha"]
        filas.append({"Fecha": fecha, "Modelo": "Entrenado", "Tasa": n1_acum / carr_acum})
        filas.append({"Fecha": fecha, "Modelo": "Forma", "Tasa": a1_acum / carr_acum})
    if len(filas) < 4:
        return None
    df = pd.DataFrame(filas)
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    chart = (
        alt.Chart(df)
        .mark_line(strokeWidth=2.5, point=True)
        .encode(
            x=alt.X("Fecha:T", title=None, axis=alt.Axis(format="%d/%m")),
            y=alt.Y("Tasa:Q", axis=alt.Axis(format="%"), title="Acierto acumulado (1er pick)"),
            color=alt.Color(
                "Modelo:N",
                scale=alt.Scale(domain=["Entrenado", "Forma"], range=[AZUL, AMBAR]),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=[
                alt.Tooltip("Fecha:T", format="%d/%m/%Y"),
                "Modelo",
                alt.Tooltip("Tasa:Q", format=".1%"),
            ],
        )
        .properties(height=230)
    )
    return _estilizar_chart(chart)
