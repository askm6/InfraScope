"""Pantalla Comparar (issue #64): dos o tres municipios lado a lado, con las mismas unidades y escalas.

Todo sale de la tabla del escenario (datos.municipios(proyecto)), así que lo que se ve aquí coincide con el
mapa, la ficha completa y el CSV. Las notas van siempre de 0 a 10 en la misma escala y el dinero en M€.
"""
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import escenario
from src.cuadro_mandos import estado
from src.cuadro_mandos import ficha
from src.cuadro_mandos import graficos
from src.cuadro_mandos.datos import c

ELEGIR = "elegir_comparados"            # el selector (Streamlit borra su valor en las pantallas donde no se dibuja)
# Indicadores de la tabla de abajo: (columna, nombre, unidad, decimales, ¿más es mejor?)
FILAS_TABLA = (
    ("nota", "Nota", "de 10", 2, True),
    ("coste_operativo_meur", "Luz y agua en los años del proyecto", "M€", 1, False),
    ("van_meur", "VAN", "M€", 1, True),
    ("tir_pct", "TIR", "%", 1, True),
    ("anios_recuperacion", "Recupera la inversión en", "años", 1, False),
    ("probabilidad_cpd", "Parecido a los CPD que ya existen", "de 1", 3, True),
    ("renovable_pct", "Electricidad renovable (comunidad)", "%", 1, True),
    ("coste_unitario_eur_m3", "Coste del agua", "€/m³", 2, False),
    ("tm_media", "Temperatura media", "°C", 1, False),
    ("dias_calor_30", "Días de más de 30 °C", "días", 0, False),
    ("n_cpd_50km", "CPD a menos de 50 km", "CPD", 0, True),
    ("aeropuerto_km", "Aeropuerto más cercano", "km", 1, False),
    ("poblacion", "Población", "habitantes", 0, True),
    ("cobertura_pct", "Cobertura de datos", "%", 0, True),
)
CSS = """<style>
.st-key-vista_comparar [data-testid="stMultiSelect"] { max-width: 100%; }
/* Como los demás selectores (estilo.py): del color del modo, no del tema de Streamlit, también en claro */
.st-key-vista_comparar [data-testid="stMultiSelect"] [role="group"] { background: var(--campo) !important;
  border: 1px solid var(--borde) !important; border-radius: 10px !important; }
.st-key-vista_comparar [data-testid="stMultiSelect"] input { color: var(--texto) !important; }
.st-key-vista_comparar [data-testid="stMultiSelect"] span[data-tag] { background: var(--acento-suave) !important;
  color: var(--texto) !important; box-shadow: inset 0 0 0 1px var(--borde-fuerte); }
.st-key-vista_comparar [data-testid="stMultiSelect"] span[data-tag] * { color: var(--texto) !important; }
.comparada { border: 1px solid var(--borde); border-radius: 18px; padding: 16px 16px 6px; background: var(--campo);
  border-top: 4px solid var(--color-serie); }
.comparada .nombre { font-family: var(--serif); font-size: 1.7rem; line-height: 1.05; }
.comparada .lugar { color: var(--suave); font-size: 0.8rem; margin: 2px 0 10px; }
.tabla-comparada { display: grid; font-size: 0.82rem; margin-top: 6px; }
.tabla-comparada > span { padding: 7px 10px 7px 0; border-bottom: 1px solid var(--borde); font-variant-numeric: tabular-nums; }
.tabla-comparada .cab { font-size: 0.64rem; letter-spacing: 0.1em; text-transform: uppercase; color: var(--suave); font-weight: 600; }
.tabla-comparada .mejor { font-weight: 700; color: var(--acento); }
.tabla-comparada small { color: var(--tenue); }
</style>"""


def _guardar():
    """Al cambiar el selector: se guarda aparte, para no perderlo al ir a otra pantalla y volver."""
    st.session_state[estado.COMPARADOS] = list(st.session_state[ELEGIR])


def _quitar(codigo):
    st.session_state[estado.COMPARADOS] = [x for x in st.session_state[estado.COMPARADOS] if x != codigo]


def _anadir(codigo):
    st.session_state[estado.COMPARADOS] = [*st.session_state[estado.COMPARADOS], codigo][-estado.MAX_COMPARADOS:]


def _sugerencias(proyecto, elegidos):
    """Si cabe alguno más: botones para añadir el mejor sitio de las mejores provincias que aún no están."""
    huecos = estado.MAX_COMPARADOS - len(elegidos)
    if huecos <= 0:
        return
    mejores = datos.provincias(proyecto)
    mejores = mejores[~mejores["codigo_ine_recomendado"].isin(elegidos)].head(huecos)
    with st.container(horizontal=True, key="sugerencias_comparar"):
        ui.html("<span class='cejilla'>Añadir rápido</span>")
        for _, p in mejores.iterrows():
            st.button(f"{p['municipio_recomendado']} · {p['provincia']}", icon=":material/add:",
                      key=f"anadir_{p['codigo_ine_recomendado']}", on_click=_anadir, args=(p["codigo_ine_recomendado"],))


def por_defecto(proyecto):
    """Para empezar: el sitio recomendado de las tres mejores provincias del escenario."""
    return datos.provincias(proyecto)["codigo_ine_recomendado"].head(estado.MAX_COMPARADOS).tolist()


def _texto(valor, decimales, unidad):
    if valor is None or pd.isna(valor):
        return "—"
    return f"{ui.numero(float(valor), decimales)} <small>{escape(unidad)}</small>"


def tabla_comparada(filas):
    """Indicadores lado a lado; el mejor de cada fila, resaltado (si hay más de uno y no empatan todos)."""
    columnas = f"grid-template-columns: minmax(0, 1.6fr) repeat({len(filas)}, minmax(0, 1fr))"
    celdas = ["<span class='cab'>Indicador</span>"] + [f"<span class='cab'>{escape(f['municipio'])}</span>" for f in filas]
    for columna, nombre, unidad, decimales, mas_es_mejor in FILAS_TABLA:
        valores = [f.get(columna) for f in filas]
        if all(v is None or pd.isna(v) for v in valores):
            continue
        numeros = pd.Series(valores, dtype=float)
        mejor = numeros.max() if mas_es_mejor else numeros.min()
        destacar = len(filas) > 1 and numeros.nunique() > 1
        celdas.append(f"<span>{escape(nombre)}</span>")
        celdas += [f"<span class='{'mejor' if destacar and v == mejor else ''}'>{_texto(v, decimales, unidad)}</span>"
                   for v in numeros]
    return f"<div class='tabla-comparada' style='{columnas}'>" + "".join(celdas) + "</div>"


def radar(filas, estilo):
    """Las 8 dimensiones de cada municipio en la misma escala (de 0 a 10)."""
    figura = go.Figure()
    etiquetas = [d.etiqueta for d in c.Dimension]
    for i, f in enumerate(filas):
        valores = [float(f[d.columna]) for d in c.Dimension]
        color = graficos.SERIES[i]
        figura.add_trace(go.Scatterpolar(r=valores + valores[:1], theta=etiquetas + etiquetas[:1], name=f["municipio"],
                                         line=dict(color=color, width=2.5), fill="toself",
                                         fillcolor=graficos.con_transparencia(color, 0.12),
                                         hovertemplate="%{theta}: %{r:.1f} de 10<extra>" + escape(f["municipio"]) + "</extra>"))
    figura.update_polars(radialaxis=dict(range=[0, 10], tickvals=[0, 2.5, 5, 7.5, 10]))
    # Margen arriba y abajo para que quepan las etiquetas de los extremos (Clima y Socioeconomía)
    return graficos.tema(figura, estilo, alto=400).update_layout(margin=dict(l=40, r=40, t=56, b=36))


def _columna(fila, proyecto, estilo, indice):
    color = graficos.SERIES[indice]
    ui.html(f"<div class='comparada' style='--color-serie:{color}'><div class='cejilla'>{escape(str(fila['ccaa']))}</div>"
            f"<div class='nombre'>{escape(fila['municipio'])}</div>"
            f"<div class='lugar'>{escape(fila['provincia'])} · puesto {ui.numero(fila['ranking'], 0)} de España</div>"
            + ui.bloque_nota(fila["nota"], estilo, [f"Cobertura de datos: {ui.numero(fila['cobertura_pct'], 0)} %"])
            + "".join(ui.nota_aviso(a) for a in ficha.avisos(fila))
            + ui.seccion("Tu centro de datos aquí") + ui.bloque_cpd(fila, proyecto) + "</div>")
    izquierda, derecha = st.columns(2)
    if izquierda.button("Ficha completa", icon=":material/description:", key=f"ficha_{fila['codigo_ine']}",
                        width="stretch"):
        ficha.abrir(proyecto, fila["codigo_ine"], estilo)
    derecha.button("Quitar", icon=":material/close:", key=f"quitar_{fila['codigo_ine']}", width="stretch",
                   on_click=_quitar, args=(fila["codigo_ine"],))


def dibujar(proyecto, estilo):
    tabla = datos.municipios(proyecto).set_index("codigo_ine", drop=False)
    if st.session_state.get(estado.COMPARADOS) is None:
        st.session_state[estado.COMPARADOS] = por_defecto(proyecto)
    elegidos = [x for x in st.session_state[estado.COMPARADOS] if x in tabla.index]
    st.session_state[ELEGIR] = elegidos
    nombres = dict(zip(tabla["codigo_ine"], tabla["municipio"] + " · " + tabla["provincia"]))
    with st.container(key="vista_comparar"):
        cabeza = st.empty()
        elegir, descarga = st.columns([4, 0.8], vertical_alignment="bottom")
        elegir.multiselect("Municipios que comparar", list(nombres), key=ELEGIR, format_func=nombres.get,
                           max_selections=estado.MAX_COMPARADOS, on_change=_guardar, label_visibility="collapsed",
                           placeholder="Escribe el nombre de un municipio (hasta 3)")
        filas = [tabla.loc[x] for x in elegidos]
        filtros = {"municipios": ", ".join(f["municipio"] for f in filas) or "ninguno"}
        cabeza.markdown(f"{ui.estilos(CSS, escenario.CSS)}{escenario.tira(proyecto, filtros=filtros)}<div class='titular'>Compara "
                        f"<em>municipios</em></div><div class='aviso' style='margin:2px 0 14px'>Hasta "
                        f"{estado.MAX_COMPARADOS} a la vez, con el mismo escenario y las mismas escalas: las notas, de "
                        "0 a 10, y el dinero, en millones de euros (M€). En la tabla, lo mejor de cada fila va en "
                        "color.</div>", unsafe_allow_html=True)
        with descarga:
            escenario.boton_csv(tabla.loc[elegidos].reset_index(drop=True), proyecto, escenario.Vista.COMPARACION,
                                filtros=filtros, etiqueta="CSV")
        _sugerencias(proyecto, elegidos)
        if not filas:
            ui.html(ui.nota_aviso("Elige dos o tres municipios arriba (o pulsa «Comparar» en la ficha de uno del mapa) "
                                  "para verlos lado a lado."))
            return
        if len(filas) == 1:
            ui.html(ui.nota_aviso("Solo hay uno: añade otro arriba para compararlos."))
        for i, (columna, fila) in enumerate(zip(st.columns(len(filas)), filas)):
            with columna:
                _columna(fila, proyecto, estilo, i)
        ui.html(ui.seccion("Las 8 dimensiones, en la misma escala"))
        st.plotly_chart(radar(filas, estilo), width="stretch", config={"displayModeBar": False},
                        key="radar_comparar")
        ui.html(ui.seccion("Indicadores lado a lado") + tabla_comparada(filas))
