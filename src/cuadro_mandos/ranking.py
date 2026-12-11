"""Pantalla de ranking: todas las provincias de la mejor a la peor, con filtro y descarga en CSV.

Cada fila se puede pulsar para ver esa provincia en el mapa. Las filas son HTML propio (no
st.dataframe) para que cambien de colores con el modo claro/oscuro.
"""
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import estado
from src.cuadro_mandos.datos import c
from src.cuadro_mandos.idioma import traducir as tr

TODAS = "Todas las comunidades"

CSS = """
<style>
.fila-ranking { display: grid; grid-template-columns: 34px 1.25fr 1fr 64px 1.35fr 96px; gap: 14px; align-items: center;
  padding: 11px 12px; border-bottom: 1px solid var(--borde); font-size: 0.86rem; border-radius: 10px;
  transition-property: background-color; transition-duration: 150ms; }
.fila-ranking.cabecera { font-size: 0.66rem; letter-spacing: 0.1em; text-transform: uppercase; color: var(--suave);
  font-weight: 600; border-bottom-color: var(--borde-fuerte); border-radius: 0; padding-top: 4px; }
.fila-ranking { padding: 7px 12px; transition-property: background-color, transform; transition-duration: 180ms; }
.fila-ranking .n { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; font-size: 0.72rem;
  font-weight: 700; color: var(--suave); background: var(--campo); box-shadow: inset 0 0 0 1px var(--borde);
  font-variant-numeric: tabular-nums; }
.fila-ranking.cabecera .n, .fila-ranking.cabecera span:first-child { background: none; box-shadow: none; }
.fila-ranking .n.p1 { background: linear-gradient(145deg, #fff1a6, #e2b100); color: #3b2c00; box-shadow: 0 3px 10px -3px #e2b100; }
.fila-ranking .n.p2 { background: linear-gradient(145deg, #f4f6fa, #a7b0be); color: #1e2633; box-shadow: none; }
.fila-ranking .n.p3 { background: linear-gradient(145deg, #f5c9a0, #b7733e); color: #3a1f08; box-shadow: none; }
.fila-ranking .pista { height: 6px; }
[class*="st-key-fila_r_"]:hover .fila-ranking { transform: translateX(3px); }
/* Sin el hueco de Streamlit entre filas (cada fila va dentro de su envoltorio stLayoutWrapper) */
.st-key-vista_ranking [data-testid="stLayoutWrapper"]:has(> [class*="st-key-fila_r_"])
  + [data-testid="stLayoutWrapper"]:has(> [class*="st-key-fila_r_"]) { margin-top: -1rem; }
.fila-ranking .muestra { width: 8px; height: 8px; border-radius: 2px; display: inline-block; margin-right: 7px; }
.fila-ranking .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.fila-ranking .pista { height: 4px; border-radius: 4px; background: var(--borde); overflow: hidden; }
.fila-ranking .pista div { height: 100%; border-radius: 4px; background: var(--acento); }
.fila-ranking .sub { color: var(--tenue); font-size: 0.74rem; margin-top: 2px; }
.fila-ranking code { font-family: 'JetBrains Mono', monospace; font-size: 0.74rem; color: var(--suave); background: none; padding: 0; }
[class*="st-key-fila_r_"]:hover .fila-ranking { background: var(--acento-suave); }
.fila-ranking.top { background: linear-gradient(90deg, color-mix(in srgb, var(--oro) 14%, transparent), transparent 70%);
  box-shadow: inset 3px 0 0 var(--oro); border-radius: 4px 10px 10px 4px; }
[class*="st-key-fila_r_"]:hover .fila-ranking.top { background: color-mix(in srgb, var(--oro) 18%, transparent); }
.fila-ranking.top2 { background: linear-gradient(90deg, color-mix(in srgb, #a7b0be 16%, transparent), transparent 70%); box-shadow: inset 3px 0 0 #a7b0be; }
.fila-ranking.top3 { background: linear-gradient(90deg, color-mix(in srgb, #b7733e 16%, transparent), transparent 70%); box-shadow: inset 3px 0 0 #b7733e; }
</style>"""


def _fila(f, estilo):
    # Medallas para los 3 primeros y barra del color de su nota; el n.º 1, resaltado (fila y barra)
    top = f" top top{f['posicion']}" if f["posicion"] <= 3 else ""
    latitud, longitud, decimales, _ = c.coordenadas_del_sitio(f)       # polígono del modelo de Olalla
    return (f"<div class='fila-ranking{top}' style='--i:{f['posicion']}'><span class='n p{f['posicion']}'>{f['posicion']}</span>"
            f"<span><b>{escape(f['provincia'])}</b><div class='sub'>{escape(str(f['ccaa']))}</div></span>"
            f"<div class='pista'><div style='width:{f['nota']:.0f}%;background:{estilo.hex_nota(f['nota'], primero=f['posicion'] == 1)}'></div></div>"
            f"<span class='num'><b>{ui.numero(f['nota'])}</b></span>"
            f"<span>{escape(f['municipio_recomendado'])}<div class='sub'>"
            f"<code>{c.coordenadas_texto(latitud, longitud, decimales)}</code></div></span>"
            f"<span class='num'>{ui.numero(f['coste_operativo_meur'])} M€{_economia(f)}</span></div>")


def _economia(f):
    """VAN y años de recuperación del municipio recomendado, debajo del coste (solo si el simulador económico
    está conectado en modo Real)."""
    if "van_meur" not in f or pd.isna(f["van_meur"]):
        return ""
    recuperacion = "" if pd.isna(f["anios_recuperacion"]) else " · " + tr(
        "{valor} años", valor=ui.numero(f["anios_recuperacion"])
    )
    return f"<div class='sub'>{tr('VAN')} {ui.numero(f['van_meur'])} M€{recuperacion}</div>"


def cabecera():
    return (f"<div class='fila-ranking cabecera'><span>#</span><span>{tr('Provincia')}</span>"
            f"<span>{tr('Nota')}</span><span></span><span>{tr('Mejor sitio y punto de referencia')}</span>"
            f"<span class='num'>{tr('Energía y agua')}</span></div>")


def _csv(filtrado):
    columnas = ["posicion", "provincia", "ccaa", "nota", "semaforo", "municipio_recomendado", "latitud", "longitud",
                *[s for s in ("sitio_poligono", "sitio_hectareas", "sitio_latitud", "sitio_longitud") if s in filtrado],
                "coste_operativo_meur", *[x for x in ("van_meur", "tir_pct", "anios_recuperacion") if x in filtrado]]
    tabla = filtrado[columnas]
    return tabla.to_csv(index=False).encode("utf-8-sig")


def dibujar(proyecto, ranking, estilo):
    with st.container(key="vista_ranking"):
        resumen = tr("Con {inversion} M€ · recuperar en {anios} años",
                     inversion=ui.numero(proyecto.inversion_meur, 0), anios=proyecto.anios)
        texto = tr("Pulsa una fila para verla en el mapa. La nota de cada provincia es la de su mejor municipio.")
        ui.html(f"{CSS}<div class='cejilla'>{resumen}</div>"
                f"<div class='titular'>{tr('Las 52 provincias,')} <em>{tr('de mejor a peor')}</em></div>"
                f"<div class='aviso' style='margin:2px 0 14px'>{texto}</div>")
        filtro, _, descarga = st.columns([1.3, 1.2, 0.8], vertical_alignment="bottom")
        comunidad = filtro.selectbox(tr("Comunidad"), [TODAS, *sorted(ranking["ccaa"].dropna().unique())],
                                     key="filtro_ranking", format_func=lambda valor: tr(TODAS) if valor == TODAS else valor,
                                     label_visibility="collapsed")
        filtrado = ranking if comunidad == TODAS else ranking[ranking["ccaa"] == comunidad]
        descarga.download_button(tr("Descargar CSV"), _csv(filtrado), file_name="ranking_provincias.csv",
                                 mime="text/csv", icon=":material/download:", use_container_width=True)
        ui.html(cabecera())
        for _, f in filtrado.iterrows():
            ui.fila_pulsable(f"r_{f['codigo_provincia']}", _fila(f, estilo), tr("Ver {provincia} en el mapa", provincia=f["provincia"]),
                             estado.elegir_provincia, (f["codigo_provincia"],))
