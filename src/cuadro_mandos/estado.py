"""Estado de la sesión: pantalla, provincia y municipio elegidos y clics en el mapa.

Para que el mapa no se recargue entero en cada clic, su clave es estable: solo cambia al cerrar la
tarjeta (volver a toda España), que es cuando hay que olvidar la selección. Los clics se leen
comparando una «firma» de lo seleccionado con la anterior, así cada clic se procesa una sola vez.
"""
from enum import Enum
from importlib import import_module

import streamlit as st


class Pantalla(Enum):
    MAPA = "Mapa"
    RANKING = "Ranking"


PROVINCIA, MUNICIPIO, VERSION_MAPA, PANTALLA, CLICS = "provincia", "municipio", "version_mapa", "pantalla", "clics"
MAPAS = ("mapa",)                     # gráficos pydeck que aceptan clics
CAPAS_PROVINCIA = ("provincias",)


def _reponer_enums():
    """Streamlit recarga los módulos al cambiar un archivo y cada Enum (Estilo, Fuente, Pantalla...) pasa a ser
    una clase nueva: el valor guardado en session_state es del Enum viejo y los selectores fallan con
    «The default value ... is not part of the options». Aquí se cambia cada valor guardado por el mismo
    miembro (por nombre) de la clase actual."""
    for clave, valor in list(st.session_state.items()):
        if not isinstance(valor, Enum):
            continue
        actual = getattr(import_module(type(valor).__module__), type(valor).__name__, None)
        if actual is not None and actual is not type(valor) and valor.name in actual.__members__:
            st.session_state[clave] = actual[valor.name]


def iniciar():
    _reponer_enums()
    for clave, valor in ((PROVINCIA, None), (MUNICIPIO, None), (VERSION_MAPA, 0), (PANTALLA, Pantalla.MAPA),
                         (CLICS, 0)):
        st.session_state.setdefault(clave, valor)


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
