"""Pantalla de ranking: todas las provincias de la mejor a la peor, con filtro y descarga en CSV.

Cada fila se puede pulsar para ver esa provincia en el mapa. Las filas son HTML propio (no
st.dataframe) para que cambien de colores con el modo claro/oscuro.
"""
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import escenario
from src.cuadro_mandos import estado
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos.datos import c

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
</style>"""


CSS_EXTRA = """<style>
.fila-ranking .calidad { display: inline-flex; vertical-align: -3px; margin-left: 5px; color: var(--tenue); cursor: help; }
.fila-ranking .calidad.mal { color: #d9a441; }
.fila-ranking .num .sub { text-align: right; }
.ranking-vacio { padding: 18px 4px; }
</style>"""

ORDEN = "orden_ranking"
ORDENES = {"nota": ":material/star: Nota", "van_meur": ":material/savings: Rentabilidad"}
METRICA = {"nota": "nota", "van_meur": "VAN (rentabilidad)"}
SOLO_RENTABLES, COMUNIDAD = "solo_rentables", "filtro_comunidad"


def _ultima_columna(f):
    """En modo Real, el VAN del proyecto en ese sitio con su TIR y cuándo se recupera; en la vista previa, el
    coste de la energía y el agua."""
    if "van_meur" not in f or pd.isna(f["van_meur"]):
        return f"<span class='num'>{ui.numero(f['coste_operativo_meur'])} M€</span>"
    tir = "TIR —" if pd.isna(f["tir_pct"]) else f"TIR {ui.numero(f['tir_pct'])} %"
    recupera = "no se recupera" if pd.isna(f["anios_recuperacion"]) else f"recupera en {ui.numero(f['anios_recuperacion'])} años"
    return f"<span class='num'>{ui.numero(f['van_meur'])} M€<div class='sub'>{tir} · {recupera}</div></span>"


def _calidad(f):
    """Icono tras el sitio recomendado: ámbar si sus datos no bastan para fiarse de la nota; suave si alguno es
    estimado (el clima y el riesgo solo existen en 29 municipios). Al pasar el ratón dice cuál."""
    if not f.get("datos_suficientes", True):
        texto = f"Datos insuficientes: sin datos de {f['dimensiones_sin_datos']}"
        return f"<span class='calidad mal' title='{escape(texto)}'>{ui.icono('warning', 15)}</span>"
    if f.get("datos_estimados"):
        texto = f"Datos estimados: {f['datos_estimados']}"
        return f"<span class='calidad' title='{escape(texto)}'>{ui.icono('info', 15)}</span>"
    return ""


def _fila(f, estilo):
    # Medallas para los 3 primeros y barra del color de su nota; el n.º 1, resaltado (fila y barra)
    top = " top" if f["posicion"] == 1 else ""
    return (f"<div class='fila-ranking{top}' style='--i:{f['posicion']}'><span class='n p{f['posicion']}'>{f['posicion']}</span>"
            f"<span><b>{escape(f['provincia'])}</b><div class='sub'>{escape(str(f['ccaa']))}</div></span>"
            f"<div class='pista'><div style='width:{f['nota'] * 10:.0f}%;background:{estilo.hex_nota(f['nota'], primero=f['posicion'] == 1)}'></div></div>"
            f"<span class='num'><b>{ui.numero(f['nota'])}</b></span>"
            f"<span>{escape(f['municipio_recomendado'])}{_calidad(f)}<div class='sub'>"
            f"<code>{c.coordenadas_texto(f['latitud'], f['longitud'])}</code></div></span>"
            f"{_ultima_columna(f)}</div>")


def _cabecera(rentable):
    return ("<div class='fila-ranking cabecera'><span>#</span><span>Provincia</span><span>Nota</span><span></span>"
            "<span>Mejor sitio y punto de referencia</span>"
            f"<span class='num'>{'VAN del proyecto' if rentable else 'Energía y agua'}</span></div>")




def _textos(orden, cuantas, proyecto):
    if cuantas == 0:
        return "Ninguna provincia <em>cumple los filtros</em>", ""
    provincias = "Las 52 provincias" if cuantas == 52 else ("1 provincia" if cuantas == 1 else f"{cuantas} provincias")
    if orden == "van_meur":
        return (f"{provincias}, de más a menos <em>rentable</em>", "El mejor sitio de cada provincia es el de más VAN "
                f"con tu proyecto, {escape(modelos_reales.precio_luz_texto(proyecto.anios))}.")
    return f"{provincias}, <em>de mejor a peor</em>", "La nota de cada provincia es la de su mejor municipio."


def _sin_resultados(solo_rentables):
    """Cuando los filtros no dejan ninguna provincia: por qué y qué probar (nunca una tabla vacía sin más)."""
    if solo_rentables:
        texto = ("Con este escenario ninguna provincia de la selección tiene un VAN positivo: el proyecto no llega a "
                 "la rentabilidad pedida (la tasa de descuento de config.yaml). Prueba otra refrigeración, más años "
                 "o quita el filtro «Solo con VAN positivo» para ver cuánto les falta.")
    else:
        texto = "Ninguna provincia cumple los filtros elegidos. Quita alguno para volver a verlas."
    return f"<div class='ranking-vacio'>{ui.nota_aviso(texto)}</div>"


def _filtrar(ranking, rentable, filtro, solo):
    """Los filtros de arriba: (provincias que quedan, {nombre: valor} de los filtros, para la tira y el CSV)."""
    comunidades = [TODAS, *sorted(ranking["ccaa"].dropna().unique())]
    for clave in (COMUNIDAD, SOLO_RENTABLES):
        estado.recordar(clave)
    if st.session_state.get(COMUNIDAD) not in (None, *comunidades):
        st.session_state[COMUNIDAD] = TODAS
    comunidad = estado.guardar(COMUNIDAD, filtro.selectbox("Comunidad", comunidades, key=COMUNIDAD,
                                                           label_visibility="collapsed"))
    solo_rentables = rentable and estado.guardar(SOLO_RENTABLES, solo.toggle("Solo con VAN positivo", key=SOLO_RENTABLES))
    filtrado = ranking if comunidad == TODAS else ranking[ranking["ccaa"] == comunidad]
    if solo_rentables:
        filtrado = filtrado[filtrado["van_meur"] > 0]
    filtros = {"comunidad": comunidad, **({"rentabilidad": "solo VAN positivo"} if solo_rentables else {})}
    return filtrado, filtros, solo_rentables


def dibujar(proyecto, ranking, estilo):
    rentable = "van_meur" in ranking.columns                      # modo Real con el simulador conectado
    estado.recordar(ORDEN)
    orden = (st.session_state.get(ORDEN) or "nota") if rentable else "nota"
    if orden != "nota":
        ranking = datos.provincias(proyecto, orden)
    with st.container(key="vista_ranking"):
        cabeza = st.empty()                    # el escenario y el titular dependen de los filtros de debajo
        filtro, medio, solo, csv_ranking, csv_todos = st.columns([1.25, 1.15, 1, 0.75, 0.85], vertical_alignment="bottom")
        if rentable:
            estado.guardar(ORDEN, medio.segmented_control("Ordenar por", list(ORDENES), format_func=ORDENES.get,
                                                          key=ORDEN, default="nota", label_visibility="collapsed"))
        filtrado, filtros, solo_rentables = _filtrar(ranking, rentable, filtro, solo)
        titular, explicacion = _textos(orden, len(filtrado), proyecto)
        cabeza.markdown(f"{ui.estilos(CSS, CSS_EXTRA, escenario.CSS)}{escenario.tira(proyecto, METRICA[orden], filtros)}"
                    f"<div class='titular'>{titular}</div>"
                    f"<div class='aviso' style='margin:2px 0 14px'>Pulsa una fila para verla en el mapa. {explicacion} "
                    f"{ui.icono('info', 13)} marca los sitios con algún dato estimado y {ui.icono('warning', 13)} los "
                    "que no tienen datos suficientes.</div>", unsafe_allow_html=True)
        with csv_ranking:
            escenario.boton_csv(filtrado, proyecto, escenario.Vista.RANKING, METRICA[orden], filtros, "Ranking")
        with csv_todos:
            # Sin métrica: esta tabla va por código INE y su columna «ranking» es el puesto por nota
            escenario.boton_csv(datos.municipios(proyecto), proyecto, escenario.Vista.MUNICIPIOS, etiqueta="Municipios")
        if filtrado.empty:
            ui.html(_sin_resultados(solo_rentables))
            return
        ui.html(_cabecera(rentable))
        for _, f in filtrado.iterrows():
            ui.fila_pulsable(f"r_{f['codigo_provincia']}", _fila(f, estilo), f"Ver {f['provincia']} en el mapa",
                             estado.elegir_provincia, (f["codigo_provincia"],))
