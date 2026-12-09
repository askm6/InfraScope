"""Ficha completa de un municipio (issue #64): todo lo que se sabe de él, con la fuente y la fecha de cada dato
y los valores estimados marcados.

Se abre en una ventana encima de la app, desde la tarjeta del mapa y desde Comparar. Sale de la misma tabla que
el resto de pantallas (datos.municipios(proyecto)), así que la nota, el VAN y los avisos coinciden con el mapa,
el ranking y el CSV.
"""
from dataclasses import dataclass
from html import escape

import pandas as pd
import streamlit as st

from src.cuadro_mandos import componentes as ui
from src.cuadro_mandos import datos
from src.cuadro_mandos import estado
from src.cuadro_mandos.datos import c


@dataclass(frozen=True)
class Indicador:
    columna: str
    nombre: str
    unidad: str
    fuente: str
    fecha: str
    decimales: int = 1
    estimable: str = ""        # dimensión cuyo dato puede venir de otro municipio (marca estimado_<dimensión>)


REE, INE_AGUA = "REE, por comunidad autónoma", "INE, suministro y saneamiento del agua (por comunidad)"
AEMET = "AEMET, estación más cercana con datos"
CPD = "PeeringDB y OpenStreetMap"
INDICADORES = {
    c.Dimension.ENERGIA: (
        Indicador("renovable_pct", "Electricidad renovable de la comunidad", "%", REE, "2025"),
        Indicador("autoabastecimiento_pct", "Autoabastecimiento eléctrico de la comunidad", "%", REE, "2025"),
        Indicador("precio_medio_eur_mwh", "Precio medio de la luz (mercado)", "€/MWh", "REE, mercado spot", "2025", 2)),
    c.Dimension.AGUA: (
        Indicador("coste_unitario_eur_m3", "Coste del agua", "€/m³", INE_AGUA, "2024", 2),
        Indicador("pct_perdidas_reales", "Pérdidas reales de la red de agua", "%", INE_AGUA, "2024")),
    c.Dimension.CLIMA: (
        Indicador("tm_media", "Temperatura media anual", "°C", AEMET, "último resumen anual", 1, "clima"),
        Indicador("dias_calor_30", "Días al año de más de 30 °C", "días", AEMET, "último resumen anual", 0, "clima")),
    c.Dimension.TELECOMUNICACIONES: (
        Indicador("n_cpd_50km", "CPD a menos de 50 km", "CPD", CPD, "2026", 0),
        Indicador("redes_max_50km", "Redes del CPD más conectado a menos de 50 km", "redes", "PeeringDB", "2026", 0),
        Indicador("dist_cpd_km", "Distancia al CPD más cercano", "km", CPD, "2026")),
    c.Dimension.SUELO_Y_RIESGOS: (
        Indicador("indice_riesgo", "Índice de riesgo sísmico e inundación (0 bajo, 1 alto)", "", "IGN (norma sísmica "
                  "NCSE-02) y MITECO (zonas inundables ARPSI)", "NCSE-02 y episodios recientes", 3, "suelo_y_riesgos"),
        Indicador("superficie_km2", "Superficie del término municipal", "km²", "IGN, líneas límite municipales",
                  "2026")),
    c.Dimension.TRANSPORTE: (
        Indicador("indice_accesibilidad_aerea", "Accesibilidad a aeropuertos (0 a 1)", "", "OurAirports", "2026", 3),
        Indicador("aeropuerto_km", "Distancia al aeropuerto más cercano", "km", "OurAirports", "2026")),
    c.Dimension.SOCIOECONOMICO: (
        Indicador("poblacion", "Población", "habitantes", "INE, padrón municipal", "2025", 0),
        Indicador("crec_10a_pct", "Crecimiento previsto de la población a 10 años", "%",
                  "INE, proyección por provincia", "2026-2036"),
        Indicador("renta_persona", "Renta media por persona", "€", "INE, renta de los hogares", "último año con dato", 0),
        Indicador("tasa_paro_aprox", "Paro registrado sobre la población", "%", "SEPE y padrón del INE", "2025"),
        Indicador("porcentaje_trabaja_fuera_municipio", "Ocupados que trabajan fuera del municipio", "%",
                  "INE, Censo anual", "2023")),
    c.Dimension.REGULATORIO_AMBIENTAL: (
        Indicador("puntuacion_ambiental", "Puntuación ambiental (100 = sin espacios protegidos cerca)", "de 100",
                  "MITECO, Red Natura 2000", "diciembre de 2025"),
        Indicador("dist_min_km", "Distancia al espacio protegido más cercano", "km", "MITECO, Red Natura 2000",
                  "diciembre de 2025"),
        Indicador("area_protegida_10km_ha", "Superficie protegida a menos de 10 km", "ha", "MITECO, Red Natura 2000",
                  "diciembre de 2025", 0)),
}
CERCANOS = (("aeropuerto_nombre", "Aeropuerto más cercano", "aeropuerto_km"),
            ("cpd_mas_cercano", "CPD más cercano", "dist_cpd_km"),
            ("espacio_mas_cercano", "Espacio protegido más cercano", "dist_min_km"))

CSS = """<style>
[data-testid="stDialog"] [role="dialog"] { background: var(--panel-solido) !important; color: var(--texto) !important;
  border: 1px solid var(--borde) !important; border-radius: 22px !important; }
.ficha-cabeza { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.ficha-cabeza .lugar { color: var(--suave); font-size: 0.84rem; margin-top: 2px; }
.ficha-cabeza .cifra { font-family: var(--serif); font-size: 2.6rem; line-height: 1; white-space: nowrap; }
.ficha-cabeza .cifra small { font-family: 'Inter', sans-serif; font-size: 0.8rem; color: var(--suave); }
.indicadores { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(0, 0.9fr) minmax(0, 1.5fr); font-size: 0.8rem; }
.indicadores > span { padding: 6px 8px 6px 0; border-bottom: 1px solid var(--borde); }
.indicadores .titulo-dim { grid-column: 1 / -1; padding-top: 12px; font-weight: 600; color: var(--texto); border-bottom: none; }
.indicadores .cab { font-size: 0.64rem; letter-spacing: 0.1em; text-transform: uppercase; color: var(--suave); font-weight: 600; }
.indicadores .valor { font-variant-numeric: tabular-nums; font-weight: 600; }
.indicadores .fuente { color: var(--suave); }
.indicadores .fuente small { display: block; color: var(--tenue); }
.estimado { display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px; font-size: 0.66rem;
  font-weight: 600; color: var(--texto); background: color-mix(in srgb, var(--oro) 22%, transparent); }
</style>"""


def avisos(fila):
    """Los avisos de un municipio, en el orden en que importan: si no es apto, si sus datos no bastan, qué
    dimensiones no tienen datos y cuáles son estimadas. Los mismos en la tarjeta del mapa, la ficha y Comparar."""
    lista = [fila["motivo_descarte"]] if not fila["apto"] else []
    if not fila.get("datos_suficientes", True):
        criticas = {c.Dimension.de_clave(d).etiqueta for d in c.DIMENSIONES_CRITICAS}
        faltan = [d for d in str(fila["dimensiones_sin_datos"]).split("; ") if d in criticas]
        lista.append(f"Datos insuficientes: no hay ningún dato de {' ni de '.join(faltan)}, que es imprescindible, así "
                     "que su nota no es fiable")
    return lista + c.dimensiones_sin_datos(fila) + c.datos_estimados(fila)


def valor_texto(fila, indicador):
    valor = fila.get(indicador.columna)
    if valor is None or pd.isna(valor):
        return "sin dato"
    return f"{ui.numero(float(valor), indicador.decimales)} {indicador.unidad}".strip()


def _estimado(fila, indicador):
    if indicador.estimable and fila.get(f"estimado_{indicador.estimable}"):
        return f"<span class='estimado' title='Dato del municipio con dato más cercano'>estimado</span>" \
               f"<small>de {escape(str(fila[f'fuente_{indicador.estimable}']))}</small>"
    return ""


def tabla_indicadores(fila):
    """HTML con cada indicador agrupado por dimensión: valor, fuente, fecha y si es estimado."""
    filas = ["<span class='cab'>Indicador</span><span class='cab'>Valor</span><span class='cab'>Fuente · fecha</span>"]
    for dimension, indicadores in INDICADORES.items():
        filas.append(f"<span class='titulo-dim'>{ui.icono(ui.ICONO_DIMENSION[dimension], 15)} {escape(dimension.etiqueta)}"
                     f" · nota {ui.numero(fila[dimension.columna])} de 10</span>")
        for i in indicadores:
            filas.append(f"<span>{escape(i.nombre)}</span><span class='valor'>{escape(valor_texto(fila, i))}</span>"
                         f"<span class='fuente'>{escape(i.fuente)} · {escape(i.fecha)}{_estimado(fila, i)}</span>")
    return "<div class='indicadores'>" + "".join(filas) + "</div>"


def _cercanos(fila):
    piezas = [f"<li><b>{escape(nombre)}:</b> {escape(str(fila[columna]))} ({ui.numero(float(fila[km]))} km)</li>"
              for columna, nombre, km in CERCANOS if pd.notna(fila.get(columna)) and pd.notna(fila.get(km))]
    return "<ul class='aviso'>" + "".join(piezas) + "</ul>" if piezas else ""


def _cabeza(fila, estilo):
    return (f"<div class='ficha-cabeza'><div><div class='cejilla'>{escape(str(fila['ccaa']))} · código INE "
            f"{escape(fila['codigo_ine'])}</div><div class='titular' style='margin:6px 0 4px'>{escape(fila['municipio'])}</div>"
            f"<div class='lugar'>{escape(fila['provincia'])} · puesto {ui.numero(fila['ranking'], 0)} de "
            f"{ui.numero(len(datos.municipios_de_espana()), 0)} municipios · {ui.chip(fila['nota'], estilo)}</div></div>"
            f"<div class='cifra'>{ui.numero(fila['nota'])}<small> / 10</small></div></div>")


@st.dialog("Ficha completa", width="large")
def abrir(proyecto, codigo_ine, estilo):
    """La ventana con la ficha del municipio en el escenario elegido."""
    fila = datos.fila_municipio(proyecto, codigo_ine)
    ui.html(CSS + _cabeza(fila, estilo))
    for aviso in avisos(fila):
        ui.html(ui.nota_aviso(aviso))
    ui.html(ui.seccion("Tu centro de datos aquí") + ui.bloque_cpd(fila, proyecto)
            + ui.seccion("Por qué saca esta nota") + ui.barras_dimensiones(fila, proyecto.pesos_dict, estilo)
            + ui.seccion("Cada dato, con su fuente") + tabla_indicadores(fila)
            + ui.seccion("Dónde está") + f"<div class='coordenadas'>{ui.icono('my_location', 15)}<code>"
            f"{c.coordenadas_texto(fila['latitud'], fila['longitud'])}</code></div>"
            "<div class='aviso'>Punto de referencia del municipio (Wikidata), no una parcela concreta. "
            f"Cobertura de datos: {ui.numero(fila['cobertura_pct'], 0)} % de los indicadores.</div>" + _cercanos(fila))
    # El cambio de pantalla va en el callback (antes de dibujar nada: cambiar el valor de un control ya dibujado da
    # error) y st.rerun() recarga la app entera, no solo la ventana, para que se vea Comparar y la ventana se cierre
    if st.button("Compararlo con otros", icon=":material/compare_arrows:", key="ficha_a_comparar", type="primary",
                 on_click=estado.comparar, args=(codigo_ine,)):
        st.rerun()
