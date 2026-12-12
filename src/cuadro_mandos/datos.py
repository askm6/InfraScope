"""Datos del cuadro de mandos: todo sale del contrato (src/cuadro_mandos/contrato.py).

Aquí solo se aplican los parámetros del usuario (pesos, inversión, años, refrigeración) y se
preparan las tablas para dibujar. No se limpia ni se transforma ningún dato de origen.
"""
import math
from dataclasses import dataclass
from enum import Enum

import pandas as pd
import streamlit as st

from src.cuadro_mandos import contrato as c
from src.cuadro_mandos import modelos_reales



class Fuente(Enum):
    """De dónde salen las notas y los costes (botón de la barra de arriba)."""
    PREVIA = ("Vista previa", "visibility")      # nota del modelo de Olalla y costes provisionales del prototipo
    REAL = ("Real", "model_training")            # los modelos del proyecto (modelos_reales.py)

    def __init__(self, etiqueta, icono):
        self.etiqueta, self.icono = etiqueta, icono


@dataclass(frozen=True)
class Proyecto:
    """Lo que el usuario quiere construir."""
    inversion_meur: float
    anios: int            # plazo en el que quiere recuperar la inversión (no es la vida útil del CPD)
    refrigeracion: c.Refrigeracion
    pesos: tuple          # ((nombre de Dimension, peso), ...) para poder usarlo de clave de caché
    fuente: Fuente = Fuente.REAL     # la app usa siempre los modelos; PREVIA solo queda para los tests
    peso_paro: float = 0.0           # parte de 1 de la nota que da el paro (más paro = más nota); 0 = no cuenta
    con_componentes: bool = False    # ¿el precio de los componentes entra en la inversión del VAN, la TIR y la recuperación?

    @property
    def pesos_dict(self):
        return {c.Dimension[nombre]: peso for nombre, peso in self.pesos}

    @property
    def potencia_mw(self):
        return self.inversion_meur / c.MEUR_POR_MW

    @property
    def energia_gwh_anual(self):
        """Electricidad total al año (TI + refrigeración), igual en todos los municipios."""
        return self.potencia_mw * c.UTILIZACION_MEDIA * c.HORAS_ANIO * self.refrigeracion.pue / 1000


def pesos_como_tupla(pesos):
    return tuple((d.name, round(float(p), 4)) for d, p in pesos.items())


@st.cache_data(show_spinner=False)
def municipios(proyecto):
    """Los 8.132 municipios con nota, semáforo, ranking y costes del periodo. En modo Real salen de los
    modelos (modelos_reales.py; si falta alguno necesario, lanza ModelosPendientes)."""
    if proyecto.fuente is Fuente.REAL:
        return modelos_reales.municipios(proyecto)
    tabla = modelos_reales.con_nota_del_modelo(c.cargar_municipios(), proyecto.pesos_dict)   # modelo de Olalla
    return c.estimar_costes(tabla, proyecto.inversion_meur, proyecto.anios,
                              proyecto.refrigeracion)


@st.cache_data(show_spinner=False)
def motivos_provincias_sin_nota(proyecto):
    """Provincias sin ningún municipio con nota y por qué (modelos_reales.motivos_provincias_sin_nota)."""
    return modelos_reales.motivos_provincias_sin_nota(municipios(proyecto))


@st.cache_data(show_spinner=False)
def provincias(proyecto):
    """Una fila por provincia, de mejor a peor, con la regla del modelo de Olalla: su municipio recomendado es
    el de mejor nota con suelo industrial (modelos_reales.ranking_provincias)."""
    tabla = municipios(proyecto)
    ranking = modelos_reales.ranking_provincias(tabla)
    # Coste y, en modo Real con el simulador económico conectado, VAN, TIR y recuperación del recomendado
    columnas = ["coste_operativo_meur", *[x for x in modelos_reales.COLUMNAS_ECONOMIA if x in tabla]]
    del_recomendado = tabla.set_index("codigo_ine")[columnas].reindex(ranking["codigo_ine_recomendado"])
    return ranking.assign(**{x: del_recomendado[x].to_numpy() for x in columnas})


# En el mapa de España, Canarias va en un recuadro abajo a la derecha, en el mar al sur de Baleares
# (solo el dibujo: las coordenadas que se enseñan son siempre las reales)
RECUADRO_CANARIAS = (7.7, 18.5)         # grados de latitud y de longitud que se mueven las islas
KM_POR_GRADO = 111.32


def al_recuadro(latitud, longitud, codigo_provincia):
    """Dónde se dibuja un punto en el mapa de España (los de Canarias, en su recuadro)."""
    if codigo_provincia in c.PROVINCIAS_CANARIAS:
        return latitud + RECUADRO_CANARIAS[0], longitud + RECUADRO_CANARIAS[1]
    return latitud, longitud


def _punto(lon, lat, codigo_provincia, recuadro):
    if recuadro:
        lat, lon = al_recuadro(lat, lon, codigo_provincia)
    # 3 decimales (unos 100 m) bastan para un contorno simplificado a 400 m y el mapa pesa menos
    return [round(lon, 3), round(lat, 3)]


@st.cache_data(show_spinner=False)
def poligonos_provincias(recuadro=False):
    """Una fila por trozo de provincia (islas incluidas) con su contorno [[lon, lat], ...]. Con
    recuadro, Canarias se dibuja en su recuadro."""
    filas = []
    for feature in c.cargar_geojson_provincias(canarias_cerca=False)["features"]:
        codigo = feature["id"]
        for poligono in feature["geometry"]["coordinates"]:
            contorno = [[_punto(lon, lat, codigo, recuadro) for lon, lat in anillo] for anillo in poligono]
            lons, lats = [lo for lo, _ in contorno[0]], [la for _, la in contorno[0]]
            filas.append({"codigo_provincia": codigo, "contorno": contorno,       # y su caja, para filtrar rápido
                          "oeste": min(lons), "sur": min(lats), "este": max(lons), "norte": max(lats)})
    return pd.DataFrame(filas)


def _superficie_km2(anillo):
    """Superficie aproximada de un anillo [[lon, lat], ...] en km² (fórmula del área de Gauss)."""
    lat_media = sum(lat for _, lat in anillo) / len(anillo)
    doble = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(anillo, anillo[1:] + anillo[:1]))
    return abs(doble) / 2 * math.cos(math.radians(lat_media)) * KM_POR_GRADO ** 2


# Rótulos que, en su punto, se salían de su provincia (grados de latitud y de longitud que se mueven):
# Pontevedra se iba al mar por las rías y la nota de Álava caía sobre el enclave de Treviño (de Burgos)
AJUSTE_ETIQUETA = {"36": (0.12, 0.22), "01": (0.12, 0.08)}


@st.cache_data(show_spinner=False)
def superficie_provincias():
    """km² de cada provincia (en las pequeñas, el nombre se escribe más pequeño)."""
    return {feature["id"]: sum(_superficie_km2(poligono[0]) for poligono in feature["geometry"]["coordinates"])
            for feature in c.cargar_geojson_provincias(canarias_cerca=False)["features"]}


def puntos_etiqueta(recuadro=True):
    """Dónde escribir el nombre de cada provincia: el municipio más cercano al centro de sus
    municipios (cae siempre en tierra, también en las islas), con Canarias movida a su recuadro."""
    tabla = c.cargar_municipios()[["codigo_provincia", "latitud", "longitud"]]
    centro = tabla.groupby("codigo_provincia")[["latitud", "longitud"]].transform("mean")
    distancia = (tabla["latitud"] - centro["latitud"]) ** 2 + (tabla["longitud"] - centro["longitud"]) ** 2
    elegidos = tabla.loc[distancia.groupby(tabla["codigo_provincia"]).idxmin().values].reset_index(drop=True)
    ajustados = [(la + AJUSTE_ETIQUETA.get(cod, (0, 0))[0], lo + AJUSTE_ETIQUETA.get(cod, (0, 0))[1], cod)
                 for la, lo, cod in zip(elegidos["latitud"], elegidos["longitud"], elegidos["codigo_provincia"])]
    dibujo = [al_recuadro(la, lo, cod) if recuadro else (la, lo) for la, lo, cod in ajustados]
    return elegidos.assign(latitud=[la for la, _ in dibujo], longitud=[lo for _, lo in dibujo],
                           km2=elegidos["codigo_provincia"].map(superficie_provincias()))


@st.cache_data(show_spinner=False)
def nombres_provincias():
    """Código y nombre de cada provincia (para el mapa sin notas del modo Real)."""
    return c.cargar_municipios()[["codigo_provincia", "provincia"]].drop_duplicates("codigo_provincia")


def municipios_de_espana():
    return c.cargar_municipios()


@st.cache_resource(show_spinner=False)
def _contornos_por_provincia():
    """Los contornos de los municipios agrupados por provincia, una sola vez y sin copias (solo se leen).
    Cargarlos tarda casi 1 s y la caché normal los copiaba enteros en cada provincia nueva."""
    return {codigo: tabla.reset_index(drop=True)
            for codigo, tabla in c.cargar_geometria_municipios().groupby("codigo_provincia")}


def contornos_de(codigo_provincia):
    """Trozos de los contornos de los municipios de una provincia."""
    return _contornos_por_provincia()[codigo_provincia]


def precargar_contornos():
    """Se llama al terminar de dibujar España: la primera provincia que se pulse ya no espera la carga."""
    _contornos_por_provincia()


def municipios_de(proyecto, codigo_provincia):
    tabla = municipios(proyecto)
    return c.ordenar_por_nota(tabla[tabla["codigo_provincia"] == codigo_provincia])


def fila_municipio(proyecto, codigo_ine):
    tabla = municipios(proyecto)
    return tabla[tabla["codigo_ine"] == codigo_ine].iloc[0]
