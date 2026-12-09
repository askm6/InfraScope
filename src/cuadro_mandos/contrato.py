"""Contrato de datos del cuadro de mandos.

La app lee los datos SOLO a través de este módulo. Aquí están los Enums (dimensiones, semáforo, prioridades, refrigeración), la carga de
datos con caché y los cálculos de presentación (aplicar los pesos que elige el usuario, nota de
cada provincia, desglose de la nota). La app no limpia ni transforma datos: eso ya lo hizo
src/cuadro_mandos/preparar_datos.py, a partir de la capa Gold.

"""
import json
from enum import Enum
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st
import yaml

RAIZ = Path(__file__).resolve().parents[2]
DATOS = RAIZ / "data" / "gold" / "cuadro_mandos"      # lo genera preparar_datos.py (no se sube a GitHub)
CONFIG = RAIZ / "config" / "config.yaml"

AVISO_PROVISIONAL = ("Puntuación provisional para el prototipo: la nota definitiva llega con el "
                     "índice de viabilidad (issue #40) y el clasificador (issue #41).")
AVISO_COSTES = ("Estimación provisional de energía y agua. El simulador completo (VAN, TIR, ROI y "
                "años para recuperar la inversión) llega con la issue #43.")

# Canarias se dibuja más cerca de la península (solo en el dibujo: las coordenadas reales no cambian)
PROVINCIAS_CANARIAS = {"35", "38"}
DESPLAZAMIENTO_CANARIAS = (7.5, 3.5)        # (grados de latitud, grados de longitud)
UTILIZACION_MEDIA = 0.7                     # fracción media de la potencia TI en uso
HORAS_ANIO = 8760


def _config():
    with open(CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


_CFG = _config()
PESOS_PROYECTO = _CFG["pesos_score"]
CPD_REFERENCIA = _CFG["cpd_referencia"]
# Coste de construir 1 MW de potencia TI según el CPD de referencia (450 M€ / 30 MW = 15 M€/MW)
MEUR_POR_MW = CPD_REFERENCIA["inversion_inicial_meur"] / CPD_REFERENCIA["potencia_ti_mw"]


# ---------------- Enums ----------------

class Dimension(Enum):
    """Las 8 dimensiones de la nota (claves de pesos_score en config.yaml)."""
    ENERGIA = ("energia", "Energía", "⚡", "Renovables y autoabastecimiento eléctrico")
    AGUA = ("agua", "Agua", "💧", "Coste del agua y pérdidas de la red")
    CLIMA = ("clima", "Clima", "🌡️", "Temperatura media y días de calor (refrigeración)")
    TELECOMUNICACIONES = ("telecomunicaciones", "Conectividad", "📡", "CPD y redes a menos de 50 km")
    SUELO_Y_RIESGOS = ("suelo_y_riesgos", "Suelo y riesgos", "🏔️", "Riesgo sísmico/inundación y superficie")
    TRANSPORTE = ("transporte", "Transporte", "✈️", "Accesibilidad a aeropuertos")
    SOCIOECONOMICO = ("socioeconomico", "Socioeconomía", "👥", "Población y crecimiento previsto")
    REGULATORIO_AMBIENTAL = ("regulatorio_ambiental", "Medio ambiente", "🌿", "Distancia a espacios protegidos")

    def __init__(self, clave, etiqueta, icono, descripcion):
        self.clave, self.etiqueta, self.icono, self.descripcion = clave, etiqueta, icono, descripcion

    @classmethod
    def de_clave(cls, clave):
        return next(d for d in cls if d.clave == clave)

    @property
    def columna(self):
        return f"dim_{self.clave}"

    @property
    def peso_proyecto(self):
        return PESOS_PROYECTO[self.clave]


class Semaforo(Enum):
    """Color de una nota de 0 a 10: verde de 7 a 10, naranja de 5 a 7 y rojo por debajo de 5."""
    VERDE = ("Muy recomendable", "#1a9850", 7.0, "●")
    NARANJA = ("Recomendable con reservas", "#f39c12", 5.0, "◐")
    ROJO = ("Poco recomendable", "#d73027", 0.0, "○")

    def __init__(self, etiqueta, color, minimo, simbolo):
        self.etiqueta, self.color, self.minimo, self.simbolo = etiqueta, color, minimo, simbolo

    @classmethod
    def de_nota(cls, nota):
        return next(s for s in cls if nota >= s.minimo)


class Prioridad(Enum):
    """Perfiles de pesos que el usuario puede elegir (cada uno suma 1)."""
    EQUILIBRADA = ("Equilibrada (pesos del proyecto)", PESOS_PROYECTO)
    ENERGIA_VERDE = ("Energía renovable", {"energia": .40, "agua": .10, "clima": .15, "telecomunicaciones": .10,
                                          "suelo_y_riesgos": .05, "transporte": .05, "socioeconomico": .05,
                                          "regulatorio_ambiental": .10})
    CONECTIVIDAD = ("Conectividad y latencia", {"energia": .15, "agua": .05, "clima": .05,
                                                "telecomunicaciones": .40, "suelo_y_riesgos": .05,
                                                "transporte": .15, "socioeconomico": .15,
                                                "regulatorio_ambiental": .0})
    REFRIGERACION = ("Agua y clima (refrigeración)", {"energia": .15, "agua": .30, "clima": .30,
                                                      "telecomunicaciones": .10, "suelo_y_riesgos": .05,
                                                      "transporte": .0, "socioeconomico": .05,
                                                      "regulatorio_ambiental": .05})
    BAJO_RIESGO = ("Mínimo riesgo", {"energia": .15, "agua": .15, "clima": .10, "telecomunicaciones": .10,
                                     "suelo_y_riesgos": .35, "transporte": .0, "socioeconomico": .05,
                                     "regulatorio_ambiental": .10})

    def __init__(self, etiqueta, pesos):
        self.etiqueta, self._pesos = etiqueta, pesos

    @property
    def pesos(self):
        """{Dimension: peso}"""
        return {d: self._pesos[d.clave] for d in Dimension}


class Refrigeracion(Enum):
    """Tecnología de refrigeración: PUE y consumo de agua (WUE, litros por kWh TI). Valores orientativos."""
    AIRE = ("Aire (free cooling)", 1.50, 0.2)
    EVAPORATIVA = ("Evaporativa", 1.35, 1.2)          # la del CPD de referencia (config.yaml)
    ADIABATICA = ("Adiabática", 1.25, 0.5)
    INMERSION = ("Inmersión líquida", 1.10, 0.05)

    def __init__(self, etiqueta, pue, wue_l_kwh):
        self.etiqueta, self.pue, self.wue_l_kwh = etiqueta, pue, wue_l_kwh


# ---------------- Carga de datos ----------------

# Lo que la app necesita de data/gold/cuadro_mandos/ (lo genera preparar_datos.py)
ARCHIVOS_NECESARIOS = ("municipios_puntuacion.parquet", "provincias.geojson", "municipios_geometria.parquet",
                       "metadatos.json")


def archivos_que_faltan():
    """Los archivos necesarios que no están (vacía si están todos). Se mira en cada carga de la página, sin
    caché: en cuanto se preparan los datos, la app los encuentra."""
    return [nombre for nombre in ARCHIVOS_NECESARIOS if not (DATOS / nombre).exists()]


@st.cache_data(show_spinner=False)
def cargar_municipios():
    """Una fila por municipio (8.132): identificación, provincia, CCAA, coordenadas, notas por
    dimensión (dim_*, 0-10), apto/motivo_descarte, marcas estimado_* y fuente_*, indicadores y la calidad
    de sus datos (calidad_datos)."""
    tabla = pd.read_parquet(DATOS / "municipios_puntuacion.parquet")
    return pd.concat([tabla, calidad_datos(tabla)], axis=1)


@st.cache_data(show_spinner=False)
def cargar_geojson_provincias(canarias_cerca=True):
    """GeoJSON de las 52 provincias; feature.id = codigo_provincia ('01'...'52')."""
    geojson = json.loads((DATOS / "provincias.geojson").read_text(encoding="utf-8"))
    if canarias_cerca:
        for feature in geojson["features"]:
            if feature["id"] in PROVINCIAS_CANARIAS:
                feature["geometry"]["coordinates"] = [
                    [[[lon + DESPLAZAMIENTO_CANARIAS[1], lat + DESPLAZAMIENTO_CANARIAS[0]] for lon, lat in anillo]
                     for anillo in poligono] for poligono in feature["geometry"]["coordinates"]]
    return geojson


@st.cache_data(show_spinner=False)
def cargar_geometria_municipios():
    """Contorno simplificado de cada municipio: una fila por trozo con codigo_ine, codigo_provincia y
    contorno ([[[lon, lat], ...], huecos...]). Para dibujar una provincia con sus municipios."""
    tabla = pd.read_parquet(DATOS / "municipios_geometria.parquet")
    # Parquet devuelve listas anidadas como arrays de numpy: se pasan a listas para poder enviarlas al mapa
    return tabla.assign(contorno=[[np.stack(anillo).tolist() for anillo in poligono] for poligono in tabla["contorno"]])


@st.cache_data(show_spinner=False)
def cargar_cpd_existentes():
    """Los 88 CPD que ya existen en España (nombre, operadores, ciudad, latitud, longitud, tipo_cpd...)."""
    return pd.read_parquet(DATOS / "cpd_existentes.parquet")


@st.cache_data(show_spinner=False)
def cargar_aeropuertos():
    return pd.read_parquet(DATOS / "aeropuertos.parquet")


@st.cache_data(show_spinner=False)
def cargar_metadatos():
    """Indicadores de cada dimensión, cuáles son estimados y avisos sobre los datos."""
    return json.loads((DATOS / "metadatos.json").read_text(encoding="utf-8"))


# ---------------- Cálculos de presentación ----------------

def normalizar_pesos(pesos):
    """{Dimension: peso >= 0} -> pesos que suman 1 (si todos son 0, los del proyecto)."""
    total = sum(max(p, 0) for p in pesos.values())
    if total == 0:
        return Prioridad.EQUILIBRADA.pesos
    return {d: max(p, 0) / total for d, p in pesos.items()}


def calcular_nota(municipios, pesos):
    """Nota de 0 a 10 de cada municipio con los pesos elegidos (media ponderada de las
    dimensiones, reescalada para que el peor municipio de España saque 0 y el mejor 10)."""
    pesos = normalizar_pesos(pesos)
    bruta = sum(municipios[d.columna] * p for d, p in pesos.items())
    rango = bruta.max() - bruta.min()
    return ((bruta - bruta.min()) / rango * 10).round(2) if rango else bruta * 0 + 5


def con_nota(municipios, pesos):
    """Copia de la tabla con las columnas nota, semaforo, color y ranking (1 = mejor de España)."""
    nota = calcular_nota(municipios, pesos)
    semaforo = nota.map(Semaforo.de_nota)
    return municipios.assign(nota=nota, semaforo=semaforo.map(lambda s: s.name),
                             color=semaforo.map(lambda s: s.color),
                             ranking=nota.rank(ascending=False, method="min").astype(int))


def ordenar_por_nota(tabla, desempate="codigo_ine", columna="nota"):
    """De mejor a peor `columna` (la nota o, en modo Real, el VAN) y, a igual valor, por código: así un
    empate se decide siempre igual, lleguen las filas en el orden que lleguen."""
    return tabla.sort_values([columna, desempate], ascending=[False, True])


COLUMNAS_RENTABILIDAD = ("van_meur", "tir_pct", "anios_recuperacion")   # las da el simulador (modo Real)


def ranking_provincias(municipios_con_nota, criterio="nota"):
    """Una fila por provincia con su mejor municipio apto (el CPD va en un solo sitio), que es el punto
    recomendado. El mejor se elige por `criterio`: la nota o, en modo Real, el VAN («van_meur», dónde es
    más rentable). Ordenado de mejor a peor; los empates, por código (el municipio de código INE más
    bajo y la provincia de código más bajo)."""
    aptos = municipios_con_nota[municipios_con_nota["apto"]]
    mejores = ordenar_por_nota(aptos, columna=criterio).drop_duplicates("codigo_provincia")
    resumen = aptos.groupby("codigo_provincia").agg(n_aptos=("codigo_ine", "size"),
                                                   nota_media=("nota", "mean"))
    columnas = ["codigo_provincia", "provincia", "codigo_ccaa", "ccaa", "nota", "semaforo", "color",
                "codigo_ine", "municipio", "latitud", "longitud",
                *[c for c in (*COLUMNAS_RENTABILIDAD, *COLUMNAS_CALIDAD) if c in municipios_con_nota]]
    tabla = mejores[columnas].rename(columns={"codigo_ine": "codigo_ine_recomendado",
                                              "municipio": "municipio_recomendado"})
    tabla = ordenar_por_nota(tabla.merge(resumen, on="codigo_provincia"), desempate="codigo_provincia",
                             columna=criterio)
    return tabla.assign(posicion=range(1, len(tabla) + 1)).reset_index(drop=True)


def desglose(fila, pesos):
    """Contribución de cada dimensión a la nota de un municipio (fila de la tabla)."""
    pesos = normalizar_pesos(pesos)
    filas = [{"dimension": d.etiqueta, "icono": d.icono, "nota_dimension": fila[d.columna],
              "peso": p, "aporte": fila[d.columna] * p} for d, p in pesos.items()]
    return pd.DataFrame(filas).sort_values("aporte", ascending=False).reset_index(drop=True)


def dimensiones_sin_datos(fila):
    """Avisos de las dimensiones en las que un municipio no tiene ningún indicador (por ejemplo, Ceuta y
    Melilla no tienen datos de energía): preparar_datos.py les pone un 5, que no es ni bueno ni malo."""
    avisos = []
    for clave, indicadores in cargar_metadatos()["dimensiones"].items():
        valores = [fila[i["columna"]] for i in indicadores if i["columna"] in fila.index]
        if valores and all(pd.isna(v) for v in valores):
            avisos.append(f"{Dimension.de_clave(clave).etiqueta}: no hay datos de este municipio, así que cuenta "
                          "como un 5 (ni a favor ni en contra)")
    return avisos


def datos_estimados(fila):
    """Lista de textos con las dimensiones de un municipio que usan datos de otro municipio."""
    avisos = []
    for clave in ("clima", "suelo_y_riesgos"):
        if fila.get(f"estimado_{clave}"):
            avisos.append(f"{Dimension.de_clave(clave).etiqueta}: dato estimado a partir de "
                          f"{fila[f'fuente_{clave}']}")
    return avisos


DIMENSIONES_CRITICAS = tuple(_CFG.get("dimensiones_criticas", ("energia", "agua", "clima")))
COLUMNAS_CALIDAD = ("datos_suficientes", "cobertura_pct", "dimensiones_sin_datos", "datos_estimados")


def _juntar(marcas, textos):
    """Por fila, los textos de las columnas marcadas, separados por «; » («» si no hay ninguna)."""
    return ["; ".join(t for t, si in zip(fila_textos, fila_marcas) if si)
            for fila_marcas, fila_textos in zip(marcas, textos)]


def calidad_datos(tabla):
    """La calidad de los datos de cada municipio, para avisar igual en la ficha, el ranking, la comparación y
    el CSV: cobertura_pct (% de indicadores con dato, propio o estimado), dimensiones_sin_datos (sin ningún
    indicador: cuentan como un 5), datos_estimados (las que usan el dato de otro municipio, y de cuál) y
    datos_suficientes (False si una dimensión crítica de config.yaml no tiene ningún dato: la nota no es fiable)."""
    dimensiones = cargar_metadatos()["dimensiones"]
    con_dato = {clave: tabla[[i["columna"] for i in lista if i["columna"] in tabla]].notna()
                for clave, lista in dimensiones.items()}
    disponibles = sum(m.sum(axis=1) for m in con_dato.values())
    total = sum(len(lista) for lista in dimensiones.values())
    sin = pd.DataFrame({clave: ~m.any(axis=1) for clave, m in con_dato.items()})
    etiquetas = [Dimension.de_clave(clave).etiqueta for clave in sin.columns]
    estimadas = [clave for clave in dimensiones if f"estimado_{clave}" in tabla]
    marcas = np.column_stack([tabla[f"estimado_{k}"].fillna(False).astype(bool).to_numpy() for k in estimadas]) \
        if estimadas else np.zeros((len(tabla), 0), bool)
    textos = np.column_stack([[f"{Dimension.de_clave(k).etiqueta} (de {f})" for f in tabla[f"fuente_{k}"]]
                              for k in estimadas]) if estimadas else np.zeros((len(tabla), 0), str)
    criticas = [d for d in DIMENSIONES_CRITICAS if d in sin]
    return pd.DataFrame({
        "datos_suficientes": ~sin[criticas].any(axis=1) if criticas else True,
        "cobertura_pct": (disponibles / total * 100).round(1),
        "dimensiones_sin_datos": _juntar(sin.to_numpy(), [etiquetas] * len(sin)),
        "datos_estimados": _juntar(marcas, textos),
    }, index=tabla.index)


def estimar_costes(municipios, inversion_meur, anios, refrigeracion):
    """Potencia que se puede construir con la inversión y coste de la energía y el agua durante
    los años indicados en cada municipio (M€). Provisional: ver AVISO_COSTES."""
    potencia_mw = inversion_meur / MEUR_POR_MW
    energia_ti_mwh = potencia_mw * UTILIZACION_MEDIA * HORAS_ANIO
    energia_mwh = energia_ti_mwh * refrigeracion.pue
    agua_m3 = energia_ti_mwh * refrigeracion.wue_l_kwh     # MWh × l/kWh = m³
    coste_energia = energia_mwh * municipios["precio_medio_eur_mwh"] * anios / 1e6
    coste_agua = agua_m3 * municipios["coste_unitario_eur_m3"] * anios / 1e6
    return municipios.assign(potencia_mw=round(potencia_mw, 1), energia_gwh_anual=round(energia_mwh / 1000, 1),
                             agua_m3_anual=round(agua_m3), coste_energia_meur=coste_energia.round(2),
                             coste_agua_meur=coste_agua.round(3),
                             coste_operativo_meur=(coste_energia + coste_agua).round(2))


def para_dibujar(latitud, longitud, codigo_provincia, canarias_cerca=True):
    """Coordenadas donde dibujar un punto (desplaza Canarias como el GeoJSON). Para mostrar al
    usuario se usan SIEMPRE las coordenadas reales."""
    if canarias_cerca and codigo_provincia in PROVINCIAS_CANARIAS:
        return latitud + DESPLAZAMIENTO_CANARIAS[0], longitud + DESPLAZAMIENTO_CANARIAS[1]
    return latitud, longitud


def enlace_google_maps(latitud, longitud):
    return f"https://www.google.com/maps?q={latitud:.5f},{longitud:.5f}"


def coordenadas_texto(latitud, longitud):
    """Con 4 decimales, los mismos que el dato de origen (src/municipios.py): son el punto de referencia del
    municipio, no una parcela, y un quinto decimal aparentaría una precisión de 1 m que no tienen."""
    return f"{latitud:.4f}, {longitud:.4f}"
