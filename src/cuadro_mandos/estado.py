"""Estado de la sesión: pantalla, provincia y municipio elegidos y clics en el mapa.

Para que el mapa no se recargue entero en cada clic, su clave es estable: solo cambia al cerrar la
tarjeta (volver a toda España), que es cuando hay que olvidar la selección. Los clics se leen
comparando una «firma» de lo seleccionado con la anterior, así cada clic se procesa una sola vez.
"""
from enum import Enum

import streamlit as st


class Pantalla(Enum):
    MAPA = "Mapa"
    RANKING = "Ranking"
    COMPARAR = "Comparar"
    PREVISIONES = "Previsiones"
    MODELOS = "Modelos"


PROVINCIA, MUNICIPIO, VERSION_MAPA, PANTALLA, CLICS = "provincia", "municipio", "version_mapa", "pantalla", "clics"
COMPARADOS = "comparados"             # códigos INE de los municipios de la pantalla Comparar (de 0 a 3)
MAX_COMPARADOS = 3
MAPAS = ("mapa",)                     # gráficos pydeck que aceptan clics
CAPAS_PROVINCIA = ("provincias",)


def iniciar():
    for clave, valor in ((PROVINCIA, None), (MUNICIPIO, None), (VERSION_MAPA, 0), (PANTALLA, Pantalla.MAPA),
                         (CLICS, 0), (COMPARADOS, None)):
        st.session_state.setdefault(clave, valor)


def recordar(clave):
    """Antes de dibujar un control: le devuelve el valor que tenía. Streamlit borra el valor de los controles
    que no se dibujan, así que al ir a otra pantalla y volver se perdían los filtros elegidos."""
    guardado = f"{clave}__guardado"
    if clave not in st.session_state and guardado in st.session_state:
        st.session_state[clave] = st.session_state[guardado]


def guardar(clave, valor):
    """Después de dibujarlo: apunta su valor para recordar() (y lo devuelve, para usarlo en línea)."""
    st.session_state[f"{clave}__guardado"] = valor
    return valor


def comparar(codigo_ine):
    """Añade un municipio a la comparación (si cabe, quitando el más antiguo) y abre la pantalla Comparar."""
    actuales = list(st.session_state.get(COMPARADOS) or [])
    if codigo_ine not in actuales:
        actuales = (actuales + [codigo_ine])[-MAX_COMPARADOS:]
    st.session_state[COMPARADOS] = actuales
    st.session_state[PANTALLA] = Pantalla.COMPARAR


def id_capa(nombre):
    """Las capas que se pueden pulsar cambian de nombre en cada clic. Streamlit apaga (deja
    translúcido) todo lo que no está seleccionado en la capa del clic; con un nombre nuevo, la
    selección vieja ya no se aplica y el mapa se ve entero sin tener que recargarlo."""
    return f"{nombre}_{st.session_state.get(CLICS, 0)}"


def clave_mapa(nombre):
    return f"{nombre}_{st.session_state[VERSION_MAPA]}"


def elegir_provincia(codigo_provincia):
    st.session_state[PROVINCIA], st.session_state[MUNICIPIO] = codigo_provincia, None
    st.session_state[PANTALLA] = Pantalla.MAPA


def elegir_municipio(codigo_ine):
    st.session_state[MUNICIPIO] = codigo_ine


def volver_a_espana():
    st.session_state[PROVINCIA], st.session_state[MUNICIPIO] = None, None
    st.session_state[VERSION_MAPA] += 1          # el mapa empieza de cero, sin la selección anterior


def _objeto(seleccion):
    """(capa, objeto) de lo seleccionado en el mapa, o (None, None)."""
    for capa, objetos in (seleccion.get("objects") or {}).items():
        if objetos:
            return capa, objetos[0]
    return None, None


def _firma(capa, objeto):
    if objeto is None:
        return None
    return capa, objeto.get("codigo_ine") or objeto.get("codigo_provincia")


def leer_clic():
    """Convierte un clic nuevo en el mapa en provincia o municipio elegido."""
    for nombre in MAPAS:
        clave = clave_mapa(nombre)
        valor = st.session_state.get(clave) or {}
        capa, objeto = _objeto(valor.get("selection") or {})
        firma, anterior = _firma(capa, objeto), st.session_state.get(f"{clave}__firma")
        st.session_state[f"{clave}__firma"] = firma
        if firma is None or firma == anterior:
            continue
        st.session_state[CLICS] += 1
        tipo = capa.rsplit("_", 1)[0]
        if tipo in ("municipios", "puestos"):
            elegir_municipio(objeto["codigo_ine"])
        elif tipo in CAPAS_PROVINCIA:
            elegir_provincia(objeto["codigo_provincia"])
