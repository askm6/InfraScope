"""InfraScope · cuadro de mandos «Mapa»: España a pantalla completa. La nota está escrita en cada provincia;
al pulsar una, la cámara vuela hasta ella, se ven sus municipios con el color de su
clase y sus mejores sitios numerados, y aparece su tarjeta. Los parámetros están en el menú «Tu proyecto» de la barra superior.

Arranque (desde la raíz del repo): streamlit run src/dashboard.py
"""
import logging

import streamlit as st
from streamlit import config as _config
from comprobar_runtime import comprobar

# Algunos controles llevan su valor actual en value= y además se cambian desde otros (los atajos de la
# inversión, Restablecer): son siempre el mismo valor, así que sobra el aviso de Streamlit por usar los dos
_config.set_option("global.disableWidgetStateDuplicationWarning", True)

from src.cuadro_mandos import barra
from src.cuadro_mandos import conceptos
from src.cuadro_mandos import contrato
from src.cuadro_mandos import datos
from src.cuadro_mandos import estado
from src.cuadro_mandos.idioma import traducir as tr
from src.cuadro_mandos import mapa
from src.cuadro_mandos import modelos_reales
from src.cuadro_mandos import pantalla
from src.cuadro_mandos import ranking
from src.cuadro_mandos import tarjetas
from src.cuadro_mandos.estilo import Estilo, inyectar_css, lienzo_de_provincia



def _capas(proyecto, tabla_provincias, estilo, elegida, tamano):
    if elegida is None:
        poligonos, puntos = datos.poligonos_provincias(recuadro=True), datos.puntos_etiqueta()
        vista = mapa.vista_espana(poligonos, *tamano)
        escala = mapa.escala_rotulos(vista.zoom)
        capas = [mapa.capa_sombra(estilo), *mapa.capas_recuadro_canarias(poligonos, estilo),
                 mapa.capa_provincias(poligonos, tabla_provincias, estilo, None), *mapa.capas_geografia(estilo),
                 *mapa.capas_brillo_mejor(poligonos, tabla_provincias, estilo),
                 *mapa.capas_nombres(tabla_provincias, puntos, estilo, escala),
                 *mapa.capas_mejor(poligonos, tabla_provincias, puntos, estilo, escala)]
        return capas, vista
    poligonos = datos.poligonos_provincias()
    municipios = datos.municipios_de(proyecto, elegida)
    recomendado = tabla_provincias.set_index("codigo_provincia").loc[elegida, "codigo_ine_recomendado"]
    fila = datos.fila_municipio(proyecto, st.session_state[estado.MUNICIPIO] or recomendado)
    contornos = datos.contornos_de(elegida)
    cerca = mapa.provincias_alrededor(poligonos, contornos)
    puntos = datos.puntos_etiqueta(recuadro=False)
    capas = [mapa.capa_provincias(cerca, tabla_provincias, estilo, elegida),
             mapa.capa_vecinas(tabla_provincias, puntos[puntos["codigo_provincia"].isin(cerca["codigo_provincia"])],
                               elegida, estilo),
             *mapa.capas_provincia(municipios, contornos, poligonos[poligonos["codigo_provincia"] == elegida], fila,
                                   estilo, tarjetas.TOP_PROVINCIA, mapa.hueco_provincia(*tamano))]
    return capas, mapa.encuadre_provincia(contornos, mapa.hueco_provincia(*tamano))


def _dibujar_mapa_sin_notas(estilo, tamano):
    """Modo Real con los modelos sin conectar: España en gris, con los nombres y sin ninguna nota."""
    poligonos, puntos = datos.poligonos_provincias(recuadro=True), datos.puntos_etiqueta()
    vista = mapa.vista_espana(poligonos, *tamano)
    capas = [mapa.capa_sombra(estilo), *mapa.capas_recuadro_canarias(poligonos, estilo),
             *mapa.capas_sin_notas(poligonos, puntos, datos.nombres_provincias(), estilo, mapa.escala_rotulos(vista.zoom)),
             *mapa.capas_geografia(estilo)]
    with st.container(key="lienzo"):
        st.pydeck_chart(mapa.deck(capas, vista, estilo), height=1000, on_select="rerun",
                        key=estado.clave_mapa("mapa"))


def dibujar_mapa(proyecto, tabla_provincias, estilo, en_mapa, tamano):
    elegida = st.session_state[estado.PROVINCIA]
    capas, vista = _capas(proyecto, tabla_provincias, estilo, elegida, tamano)
    with st.container(key="lienzo"):
        st.pydeck_chart(mapa.deck(capas, vista, estilo), height=1000, on_select="rerun",
                        key=estado.clave_mapa("mapa"))
    if elegida is not None:
        lienzo_de_provincia()


def main():
    st.set_page_config(page_title=tr("InfraScope · Dónde construir tu centro de datos"), page_icon=":material/dns:",
                       layout="wide", initial_sidebar_state="collapsed")
    estilo = Estilo.actual()
    inyectar_css(estilo)
    errores, _ = comprobar(contrato.RAIZ)
    if errores:
        logging.getLogger(__name__).error("Paquete de datos: %s", "; ".join(errores))
        st.error(tr(
            "InfraScope no puede cargar los datos necesarios. "
            "Pide a la persona responsable que revise el paquete de datos."
        ))
        return
    estado.iniciar()
    estado.leer_clic()
    vista, proyecto = barra.dibujar()
    tamano = pantalla.tamano()                         # el mapa, a la medida de la ventana
    try:
        tabla_provincias = datos.provincias(proyecto)
    except modelos_reales.ModelosPendientes as faltan:  # modo Real sin los modelos: lo dice y no inventa nada
        _dibujar_mapa_sin_notas(estilo, tamano)
        tarjetas.modelos_pendientes(faltan.pendientes)
        return
    elegida = st.session_state[estado.PROVINCIA]
    if elegida is not None and elegida not in set(tabla_provincias["codigo_provincia"]):
        # Provincia sin ningún municipio con nota (p. ej. Ceuta o Melilla con el modelo de Olalla): no hay
        # ficha que enseñar, así que se vuelve a España y se dice por qué
        estado.volver_a_espana()
        st.toast(tr("Esa provincia no tiene nota: ningún municipio tiene datos suficientes."), icon=":material/info:")
    en_mapa = vista is estado.Pantalla.MAPA
    dibujar_mapa(proyecto, tabla_provincias, estilo, en_mapa, tamano)
    if vista is estado.Pantalla.RANKING:
        ranking.dibujar(proyecto, tabla_provincias, estilo)
        return
    if vista is estado.Pantalla.CONCEPTOS:
        conceptos.dibujar()
        return
    if st.session_state[estado.PROVINCIA] is None:
        tarjetas.top(tabla_provincias, proyecto, estilo)
        datos.precargar_contornos()            # con la pantalla ya dibujada: no retrasa nada de lo que se ve
        return
    with st.container(key="controles_provincia"):
        tarjetas.volver()
        tarjetas.leyenda_provincia(datos.municipios_de(proyecto, elegida), estilo)
    tarjetas.detalle(proyecto, tabla_provincias, estilo)

