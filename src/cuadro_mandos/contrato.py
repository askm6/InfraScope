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

AVISO_PROVISIONAL = "Puntuación provisional para el prototipo."
AVISO_COSTES = ("Estimación provisional de energía y agua. El simulador completo (VAN, TIR, ROI y "
                "años para recuperar la inversión) todavía no está disponible.")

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
# Coste de construir y equipar 1 MW de potencia TI de un CPD de alquiler (colocation), sin los servidores, que
# los pone el cliente. SUPUESTO: unos 9 M€/MW a partir de KPMG (2026), «Benchmarking capex and opex in the
# global data centre market»: construcción 6,7 M$/MW + equipos 3,5 M$/MW en España (≈ 8,8 M€/MW).
# No se usan los 15 M€/MW del CPD de referencia (450 M€ / 30 MW) porque incluyen los servidores, y los
# ingresos del simulador económico son solo el alquiler de la potencia (€/kW y mes): mezclar los dos daba
# un VAN negativo en toda España. Está dentro de rango_inversion_meur_mw de config.yaml.
MEUR_POR_MW = 9.0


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
    """Color de una nota de 0 a 100: verde de 67 a 100, naranja de 44 a 67 y rojo por debajo de 44."""
    VERDE = ("Muy recomendable", "#1a9850", 67.0, "●")
    NARANJA = ("Recomendable con reservas", "#f39c12", 44.0, "◐")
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
    dimensión (dim_*, 0-100), apto/motivo_descarte, marcas estimado_* y fuente_*, e indicadores."""
    return pd.read_parquet(DATOS / "municipios_puntuacion.parquet")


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
    """Nota de 0 a 100 de cada municipio con los pesos elegidos (media ponderada de las
    dimensiones, reescalada para que el peor municipio de España saque 0 y el mejor 100)."""
    pesos = normalizar_pesos(pesos)
    bruta = sum(municipios[d.columna] * p for d, p in pesos.items())
    rango = bruta.max() - bruta.min()
    return ((bruta - bruta.min()) / rango * 100).round(2) if rango else bruta * 0 + 50


def con_nota(municipios, pesos):
    """Copia de la tabla con las columnas nota, semaforo, color y ranking (1 = mejor de España)."""
    nota = calcular_nota(municipios, pesos)
    semaforo = nota.map(Semaforo.de_nota)
    return municipios.assign(nota=nota, semaforo=semaforo.map(lambda s: s.name),
                             color=semaforo.map(lambda s: s.color),
                             ranking=nota.rank(ascending=False, method="min").astype(int))


def ordenar_por_nota(tabla, desempate="codigo_ine"):
    """De mejor a peor nota y, a igual nota, por código: así un empate se decide siempre igual, lleguen las
    filas en el orden que lleguen (la nota va redondeada a 2 decimales y hay empates)."""
    return tabla.sort_values(["nota", desempate], ascending=[False, True])


def ranking_provincias(municipios_con_nota):
    """Una fila por provincia: su nota es la de su mejor municipio apto (el CPD va en un solo
    sitio) y ese municipio es el punto recomendado. Ordenado de mejor a peor; los empates, por código
    (el municipio de código INE más bajo y la provincia de código más bajo)."""
    aptos = municipios_con_nota[municipios_con_nota["apto"]]
    mejores = ordenar_por_nota(aptos).drop_duplicates("codigo_provincia")
    resumen = aptos.groupby("codigo_provincia").agg(n_aptos=("codigo_ine", "size"),
                                                   nota_media=("nota", "mean"))
    columnas = ["codigo_provincia", "provincia", "codigo_ccaa", "ccaa", "nota", "semaforo", "color",
                "codigo_ine", "municipio", "latitud", "longitud"]
    tabla = mejores[columnas].rename(columns={"codigo_ine": "codigo_ine_recomendado",
                                              "municipio": "municipio_recomendado"})
    tabla = ordenar_por_nota(tabla.merge(resumen, on="codigo_provincia"), desempate="codigo_provincia")
    return tabla.assign(posicion=range(1, len(tabla) + 1)).reset_index(drop=True)


def desglose(fila, pesos):
    """Contribución de cada dimensión a la nota de un municipio (fila de la tabla)."""
    pesos = normalizar_pesos(pesos)
    filas = [{"dimension": d.etiqueta, "icono": d.icono, "nota_dimension": fila[d.columna],
              "peso": p, "aporte": fila[d.columna] * p} for d, p in pesos.items()]
    return pd.DataFrame(filas).sort_values("aporte", ascending=False).reset_index(drop=True)


PROVINCIAS_SIN_EMBALSES = ("07", "35", "38", "51", "52")      # Baleares, Canarias, Ceuta y Melilla: sin cuenca en el boletín


def cobertura_datos_pct(fila, pesos):
    """% del peso de la nota que tiene dato en este municipio (100 = todas las dimensiones con nota). Las que no
    tienen dato no cuentan y su peso se reparte entre las demás (modo Real)."""
    pesos = normalizar_pesos(pesos)
    con_dato = sum(p for d, p in pesos.items() if not pd.isna(fila.get(d.columna)))
    return 100 * con_dato / sum(pesos.values())


def dimensiones_sin_datos(fila):
    """Avisos de las dimensiones en las que un municipio no tiene ningún indicador (por ejemplo, Ceuta y
    Melilla no tienen datos de energía): preparar_datos.py les pone un 5, que no es ni bueno ni malo. En modo
    Real (nota del modelo de Olalla) esa dimensión no cuenta y su peso se reparte entre las demás."""
    avisos = []
    if fila.get("fuente_nota") in ("viabilidad_olalla", "mejor_sitio"):       # modo Real: el modelo de Olalla no usa ese 5
        for d in Dimension:
            if pd.isna(fila.get(d.columna)):
                avisos.append(f"{d.etiqueta}: no hay datos de este municipio, así que no cuenta en la nota "
                              "(su peso se reparte entre las demás)")
        return avisos
    for clave, indicadores in cargar_metadatos()["dimensiones"].items():
        valores = [fila[i["columna"]] for i in indicadores if i["columna"] in fila.index]
        if valores and all(pd.isna(v) for v in valores):
            avisos.append(f"{Dimension.de_clave(clave).etiqueta}: no hay datos de este municipio, así que cuenta "
                          "como un 50 (ni a favor ni en contra)")
    return avisos


def datos_estimados(fila):
    """Lista de textos con las dimensiones de un municipio que usan datos de otro municipio."""
    avisos = []
    for clave in ("clima", "suelo_y_riesgos"):
        if fila.get(f"estimado_{clave}"):
            avisos.append(f"{Dimension.de_clave(clave).etiqueta}: dato estimado a partir de "
                          f"{fila[f'fuente_{clave}']}")
    return avisos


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


def coordenadas_texto(latitud, longitud, decimales=4):
    """Con 4 decimales, los mismos que el dato de origen (src/municipios.py): son el punto de referencia del
    municipio, no una parcela, y un quinto decimal aparentaría una precisión de 1 m que no tienen. Las del
    polígono industrial del modelo de Olalla van con 5, como las da el modelo."""
    return f"{latitud:.{decimales}f}, {longitud:.{decimales}f}"


def coordenadas_del_sitio(fila):
    """(latitud, longitud, decimales, explicación) del sitio que se enseña: el polígono industrial que elige el
    modelo de Olalla (viabilidad_olalla.elegir_sitio) si el municipio tiene uno; si no, el punto de referencia
    del municipio. `fila` es una fila de municipios o del ranking de provincias."""
    latitud, longitud = fila.get("sitio_latitud"), fila.get("sitio_longitud")
    if latitud is not None and longitud is not None and not (pd.isna(latitud) or pd.isna(longitud)):
        hectareas = fila.get("sitio_hectareas")
        tamano = f", {hectareas:.1f} ha".replace(".", ",") if hectareas is not None and not pd.isna(hectareas) else ""
        return (latitud, longitud, 5, f"Polígono industrial {fila.get('sitio_poligono')}{tamano}: el que elige el "
                "modelo, el más cercano al nudo de REE con capacidad. No se sabe si tiene parcelas libres.")
    return (fila["latitud"], fila["longitud"], 4,
            "Punto de referencia del municipio, no una parcela concreta (no tiene polígono industrial registrado).")
