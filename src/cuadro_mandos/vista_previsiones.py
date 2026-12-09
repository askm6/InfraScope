"""Pantalla Previsiones (issue #64): cada serie prevista con lo que pasó antes, su intervalo de incertidumbre y
sus límites, hasta los años del proyecto elegido.

Solo lee lo que escribe el modelo (python -m src.previsiones_pol): la historia, la previsión y el error de cada
candidato. Si falta algo, lo dice con la orden que lo crea, en vez de dibujar un gráfico vacío.
"""
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import escenario
from src.cuadro_mandos import estado
from src.cuadro_mandos import graficos
from src.cuadro_mandos import modelos_reales

SERIE, AMBITO = "serie_prevista", "ambito_previsto"
REFERENCIA = "estacional_ingenuo"          # repetir el mismo mes del año anterior: lo que hay que mejorar
SERIES = {   # nombre -> (cómo se llama en pantalla, de dónde sale)
    "precio_luz": ("Precio de la luz", "media mensual del mercado eléctrico (REE)"),
    "demanda_electrica": ("Demanda eléctrica de España", "demanda mensual (REE)"),
    "demanda_electrica_ccaa": ("Demanda eléctrica por comunidad", "demanda mensual de cada comunidad (REE)"),
    "renovable_pct": ("Electricidad renovable por comunidad", "% renovable de lo generado cada mes (REE)"),
    "embalses_pct": ("Llenado de los embalses por cuenca", "% de la capacidad, media del mes (MITECO)"),
    "coste_agua": ("Coste del agua por comunidad", "€/m³, un dato cada dos años (INE)"),
}
LIMITES = {
    "precio_luz": "La crisis de 2021 y 2022 (gas y guerra) dispara los errores: ningún modelo la vio venir. Sin datos "
                  "de fuera (gas, mercado de futuros) no se puede prever mejor, así que el intervalo es muy ancho: "
                  "tómalo como un escenario, no como un pronóstico.",
    "demanda_electrica": "Es una sola serie de España hasta diciembre de 2025, y la demanda cambia poco de un año a "
                         "otro: repetir el año anterior es difícil de mejorar.",
    "demanda_electrica_ccaa": "REE da datos rotos o a medias por comunidad desde julio de 2026 (alguna al triple, "
                              "Cantabria en negativo): las series se cortan en junio de 2026.",
    "renovable_pct": "Depende del viento y de la lluvia de cada año, que no se pueden prever: el intervalo lo recoge. "
                     "Las series se cortan en junio de 2026 por los datos rotos de REE.",
    "embalses_pct": "Depende de la lluvia de cada año, que no se puede prever: el intervalo lo recoge.",
    "coste_agua": "Solo hay 5 datos (uno cada dos años de 2016 a 2024): no da para entrenar ni para medir el error, "
                  "así que es una tendencia lineal, sin intervalo.",
}
CSS = """<style>
.st-key-vista_previsiones [data-testid="stSelectbox"] { max-width: 420px; }
.limites { display: grid; gap: 6px; margin-top: 4px; }
.cifras-prevision { display: flex; flex-wrap: wrap; gap: 8px; margin: 4px 0 6px; }
.cifras-prevision .metrica { min-width: 160px; }
</style>"""


def _cargar():
    """(historia, previsiones, métricas) o el texto que explica qué falta."""
    try:
        return (modelos_reales.historia_previsiones(), modelos_reales.previsiones_completas(),
                modelos_reales.metricas_previsiones()), None
    except modelos_reales.ModeloNoConectado as falta:
        return None, str(falta)


def _eje_x(tabla):
    """Fecha de cada punto: la del mes o, en las series anuales, el 1 de julio de su año."""
    return tabla["fecha"].where(tabla["fecha"].notna(), pd.to_datetime(tabla["anio"].astype(str) + "-07-01"))


def grafico(historia, futuro, unidad, estilo):
    """Lo observado (línea continua), lo previsto (discontinua, más clara si se extrapola) y el intervalo del 95 %."""
    p = estilo.paleta
    color = graficos.SERIES[1]
    figura = go.Figure()
    con_intervalo = futuro["inferior"].notna().any()
    if con_intervalo:
        x = _eje_x(futuro)
        figura.add_trace(go.Scatter(x=pd.concat([x, x[::-1]]), y=pd.concat([futuro["superior"], futuro["inferior"][::-1]]),
                                    fill="toself", fillcolor=graficos.con_transparencia(color, 0.16), line=dict(width=0),
                                    name="Intervalo aprox. del 95 %", hoverinfo="skip"))
    figura.add_trace(go.Scatter(x=_eje_x(historia), y=historia["valor"], name="Lo que pasó", mode="lines",
                                line=dict(color=p.texto, width=1.8),
                                hovertemplate="%{x|%m/%Y}: %{y:,.2f} " + unidad + "<extra>observado</extra>"))
    for extrapolado, tramo in futuro.groupby("extrapolado"):
        figura.add_trace(go.Scatter(
            x=_eje_x(tramo), y=tramo["valor"], mode="lines" if len(tramo) > 1 else "markers",
            name="Previsión (repite el último año)" if extrapolado else "Previsión",
            line=dict(color=color, width=2.2, dash="dot" if extrapolado else "dash"),
            hovertemplate="%{x|%m/%Y}: %{y:,.2f} " + unidad + "<extra>previsto</extra>"))
    figura.update_yaxes(title_text=unidad)
    return graficos.tema(figura, estilo, alto=400)


def _error(metricas, serie, ambito):
    """Frase con el error del elegido y el de la referencia en la prueba (el 20 % más reciente)."""
    tabla = metricas[(metricas["serie"] == serie) & (metricas["ambito"] == ambito)]
    if not tabla["elegido"].any():
        return "Sin medida del error: con tan pocos datos no se puede reservar una parte para probar."
    elegido = tabla[tabla["elegido"]].iloc[0]
    referencia = tabla[tabla["candidato"] == REFERENCIA]
    texto = (f"Modelo elegido en la validación año a año: <b>{escape(elegido['candidato'])}</b> "
             f"({escape(elegido['autor'])}). Error medio en la prueba: {ui.numero(elegido['mae_prueba'], 2)}")
    if referencia.empty:
        return texto + "."
    ref = referencia.iloc[0]["mae_prueba"]
    if elegido["mae_prueba"] < ref:
        return texto + (f", un {ui.numero((1 - elegido['mae_prueba'] / ref) * 100, 0)} % menos que repetir el año "
                        f"anterior ({ui.numero(ref, 2)}).")
    return texto + (f": <b>no mejora</b> a repetir el año anterior ({ui.numero(ref, 2)}). Tómala con cuidado.")


def _elegir(historia):
    nombres = [s for s in SERIES if s in set(historia["serie"])]
    for clave in (SERIE, AMBITO):
        estado.recordar(clave)                       # al volver de otra pantalla, la serie que se miraba
    if st.session_state.get(SERIE) not in (None, *nombres):
        st.session_state[SERIE] = nombres[0]
    serie = estado.guardar(SERIE, st.selectbox("Serie", nombres, format_func=lambda s: SERIES[s][0], key=SERIE,
                                               label_visibility="collapsed"))
    ambitos = sorted(historia.loc[historia["serie"] == serie, "ambito"].unique())
    if len(ambitos) == 1:
        return serie, ambitos[0]
    if st.session_state.get(AMBITO) not in ambitos:
        st.session_state[AMBITO] = ambitos[0]
    return serie, estado.guardar(AMBITO, st.selectbox("Ámbito", ambitos, key=AMBITO, label_visibility="collapsed"))


def dibujar(proyecto, estilo):
    with st.container(key="vista_previsiones"):
        ui.html(f"{ui.estilos(CSS, escenario.CSS)}{escenario.tira(proyecto)}<div class='titular'>Lo que viene: <em>previsiones</em></div>"
                f"<div class='aviso' style='margin:2px 0 14px'>Hasta los {proyecto.anios} años de tu proyecto. La "
                "línea continua es lo que pasó y la discontinua lo previsto. La banda, cuando la hay, es un intervalo "
                "aproximado del 95 %: ±1,96 veces el error de la prueba, que se abre con el tiempo. Supone que el "
                "modelo se equivocará como en la prueba; no se ha comprobado cuántas veces acierta.</div>")
        cargado, falta = _cargar()
        if falta:
            ui.html(ui.nota_aviso(f"Aún no hay previsiones que enseñar. {falta}"))
            return
        historia, previstas, metricas = cargado
        izquierda, derecha = st.columns(2, vertical_alignment="bottom")
        with izquierda:
            serie, ambito = _elegir(historia)
        pasado = historia[(historia["serie"] == serie) & (historia["ambito"] == ambito)]
        futuro = previstas[(previstas["serie"] == serie) & (previstas["ambito"] == ambito)]
        por_anio = 12 if (futuro["frecuencia"] == "mensual").all() else 1
        futuro = futuro.sort_values(["anio", "mes"]).head(proyecto.anios * por_anio)      # los años del proyecto
        if futuro.empty:
            ui.html(ui.nota_aviso(f"No hay previsión de {SERIES[serie][0].lower()} en {ambito}: el modelo no la pudo "
                                  "calcular (ver docs/previsiones_pol.md)."))
            return
        unidad = futuro["unidad"].iloc[0]
        origen = SERIES[serie][1]
        derecha.markdown(f"<div class='aviso'>{escape(origen[0].upper() + origen[1:])}. Datos hasta "
                         f"{escape(str(futuro['corte'].iloc[0]))}.</div>", unsafe_allow_html=True)
        st.plotly_chart(grafico(pasado, futuro, unidad, estilo), width="stretch",
                        config={"displayModeBar": False}, key="grafico_prevision")
        ui.html(f"<div class='aviso'>{_error(metricas, serie, ambito)}</div>"
                + ui.seccion("Límites de esta previsión")
                + "<div class='limites'>" + ui.nota_aviso(LIMITES[serie])
                + ui.nota_aviso("Pasado lo que dura la prueba, el modelo ya no se ha comprobado: repite el perfil de su "
                                "último año (línea de puntos) y el intervalo se abre con la raíz del tiempo.")
                + "</div>")
