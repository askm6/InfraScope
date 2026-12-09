"""Viabilidad de un CPD por municipio y por provincia, con el sitio recomendado (issues #56 y #87).

Parte del modelo de Olalla: junto a la regresión logística de modelo_olalla.py (¿qué municipios se
parecen a los que ya tienen CPD?), esta fórmula responde a «¿dónde es más adecuado instalar un
CPD?» con criterios explícitos y pesos. Fórmulas, leyenda y límites en docs/modelos.md.

Cómo se calcula:
  1. Cada indicador se transforma: logaritmo (log1p) si está muy sesgado, recorte de extremos
     (winsorización, percentiles 1 y 99) y escala mín-máx de 0 a 1. Si el indicador resta
     (más es peor), se usa 1 - valor. Un indicador constante no diferencia a nadie y se excluye.
  2. Nota de cada criterio (dimensión) = 100 × media de sus indicadores con dato (de 0 a 100).
  3. Nota del municipio = Σ peso × nota del criterio, solo con los criterios que tienen dato
     (sus pesos se reparten para que sigan sumando 1). Aporte = peso × nota; los aportes suman la nota.
  4. Sin datos de un criterio crítico (energía o agua): "datos insuficientes", sin nota. Si cumple
     un filtro eliminatorio (Red Natura 2000): "descartado", sin nota. Siempre con el motivo.
  5. Provincia: el municipio recomendado es el de mejor nota que tiene suelo industrial
     registrado (si ninguno lo tiene, el de mejor nota). La nota y el color de la provincia son
     los de ese municipio. Dentro de él, el sitio es el polígono industrial más cercano al nudo
     de REE con capacidad.

Los indicadores, pesos, filtros, semáforo y perfiles están en la sección `viabilidad_olalla` de
config/config.yaml. No hay nada aleatorio: con los mismos datos y perfil, el mismo resultado.

Uso desde la raíz del proyecto:
    python -m src.modelos.viabilidad_olalla                      # perfil equilibrado
    python -m src.modelos.viabilidad_olalla --perfil bajo_riesgo  # otro perfil
    python -m pytest tests/test_viabilidad_olalla.py
"""
import argparse
import math
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src import lago

RAIZ = Path(__file__).resolve().parents[2]
RUTA_CONFIG = RAIZ / "config" / "config.yaml"
SECCION = "viabilidad_olalla"
NOMBRE_MUNICIPIOS = "viabilidad_olalla_municipios"      # data/gold/...parquet
NOMBRE_PROVINCIAS = "viabilidad_olalla_provincias"      # data/gold/...parquet y .csv

NOTA_MIN, NOTA_MAX = 0.0, 100.0
PERFIL_EQUILIBRADO = "equilibrada"
RADIO_TIERRA_KM = 6371.0
KM_MISMO_MUNICIPIO = 0.5                # más lejos que esto, el dato es de otro municipio

# Estado de la nota de un municipio
CON_NOTA = "con nota"
DATOS_INSUFICIENTES = "datos insuficientes"
DESCARTADO = "descartado"

# Estado de cada criterio de un municipio
REAL = "real"
ESTIMADO = "estimado"
SIN_DATOS = "sin datos"

# Semáforo por defecto (el de config.yaml y el del mapa): verde >= 67, naranja >= 44, rojo < 44
SEMAFORO = {"verde": {"minimo": 67.0, "color": "#1a9850"},
            "naranja": {"minimo": 44.0, "color": "#f39c12"},
            "rojo": {"minimo": NOTA_MIN, "color": "#d73027"}}
SIN_NOTA_COLOR = "#bdbdbd"              # gris: provincia sin ningún municipio con nota
SIGNIFICADO = {"verde": "probabilidad alta de ser adecuada", "naranja": "probabilidad media",
               "rojo": "probabilidad baja", "sin nota": "no se puede puntuar (faltan datos)"}

NOMBRES = {"energia": "disponibilidad eléctrica", "agua": "agua", "clima": "clima (refrigeración)",
           "telecomunicaciones": "conectividad", "suelo_y_riesgos": "suelo y riesgos",
           "transporte": "accesibilidad", "socioeconomico": "cercanía a clientes y empleo",
           "regulatorio_ambiental": "medioambiente"}

# Criterios que el análisis debería tener y para los que no hay datos en el proyecto
DATOS_QUE_FALTAN = {
    "riesgo de incendio forestal": "no hay ninguna fuente en el proyecto",
    "carreteras": "no hay datos de red viaria; la accesibilidad solo mide aeropuertos",
    "fibra óptica": "solo hay cobertura de 29 municipios grandes (casi todos ~100 %); estimarla para el "
                    "resto exageraría la fibra rural, así que no se usa",
    "inundación y sismo": "solo hay datos reales de 29 municipios; el resto toma el valor del más cercano "
                          "(marcado como estimado)",
    "clima": "solo hay datos reales de 29 municipios; el resto toma el valor del más cercano",
}

SENTIDOS = ("suma", "resta")
TRANSFORMACIONES = ("ninguna", "log")


# ---------------- Configuración ----------------

@dataclass(frozen=True)
class Indicador:
    columna: str
    sentido: str = "suma"                # suma: más es mejor · resta: más es peor
    transformacion: str = "ninguna"      # ninguna | log
    estimado: bool = False               # se rellena con el municipio con dato más cercano

    def __post_init__(self):
        if self.sentido not in SENTIDOS:
            raise ValueError(f"{self.columna}: sentido debe ser 'suma' o 'resta', no {self.sentido!r}.")
        if self.transformacion not in TRANSFORMACIONES:
            raise ValueError(f"{self.columna}: transformacion debe ser 'ninguna' o 'log', "
                             f"no {self.transformacion!r}.")


@dataclass(frozen=True)
class Configuracion:
    """Lo que necesita el cálculo. Normalmente sale de config.yaml con cargar_configuracion()."""
    indicadores: dict                    # {dimension: [Indicador, ...]}
    pesos: dict                          # {dimension: peso}, sin normalizar
    criticas: tuple = ()                 # dimensiones sin las que no hay nota
    filtros: dict = field(default_factory=dict)          # {columna booleana: motivo}
    recorte_percentiles: tuple = (1, 99)
    perfiles: dict = field(default_factory=dict)         # {nombre: {dimension: peso}}
    semaforo: dict = field(default_factory=lambda: dict(SEMAFORO))   # {color: {minimo, color}}

    def __post_init__(self):
        desconocidas = [d for d in self.criticas if d not in self.indicadores]
        if desconocidas:
            raise ValueError(f"Dimensiones críticas que no tienen indicadores: {', '.join(desconocidas)}.")
        inferior, superior = self.recorte_percentiles
        if not 0 <= inferior < superior <= 100:
            raise ValueError("recorte_percentiles debe ser [inferior, superior] con 0 <= inferior < superior <= 100.")

    def pesos_de(self, perfil=PERFIL_EQUILIBRADO):
        """Pesos de un perfil: 'equilibrada' son los de config; el resto, los de `perfiles`."""
        if perfil == PERFIL_EQUILIBRADO:
            return self.pesos
        if perfil not in self.perfiles:
            disponibles = ", ".join([PERFIL_EQUILIBRADO, *self.perfiles])
            raise ValueError(f"Perfil desconocido: {perfil!r}. Disponibles: {disponibles}.")
        return self.perfiles[perfil]


def cargar_configuracion(ruta=RUTA_CONFIG):
    """Lee la sección viabilidad_olalla de config.yaml."""
    with open(ruta, encoding="utf-8") as f:
        seccion = yaml.safe_load(f)[SECCION]
    indicadores = {dimension: [Indicador(**i) for i in lista]
                   for dimension, lista in seccion["indicadores"].items()}
    return Configuracion(indicadores=indicadores, pesos=seccion["pesos"],
                         criticas=tuple(seccion.get("dimensiones_criticas", ())),
                         filtros=seccion.get("filtros") or {},
                         recorte_percentiles=tuple(seccion.get("recorte_percentiles", (1, 99))),
                         perfiles=seccion.get("perfiles") or {},
                         semaforo=seccion.get("semaforo") or dict(SEMAFORO))


# ---------------- Pesos ----------------

def validar_pesos(pesos, dimensiones):
    """Comprueba los pesos y los devuelve normalizados para que sumen 1.

    Errores claros (ValueError) si: falta o sobra alguna dimensión, algún peso no es un número
    finito, algún peso es negativo o todos suman 0.
    """
    dimensiones = list(dimensiones)
    sobran = [d for d in pesos if d not in dimensiones]
    faltan = [d for d in dimensiones if d not in pesos]
    if sobran:
        raise ValueError(f"Pesos de dimensiones desconocidas: {', '.join(sobran)}.")
    if faltan:
        raise ValueError(f"Faltan los pesos de: {', '.join(faltan)}.")
    for dimension in dimensiones:
        peso = pesos[dimension]
        if isinstance(peso, bool) or not isinstance(peso, (int, float)) or not math.isfinite(peso):
            raise ValueError(f"El peso de {dimension} debe ser un número finito, no {peso!r}.")
        if peso < 0:
            raise ValueError(f"El peso de {dimension} es negativo ({peso}): los pesos deben ser >= 0.")
    total = sum(pesos[d] for d in dimensiones)
    if total == 0:
        raise ValueError("Los pesos suman 0: al menos una dimensión debe tener peso mayor que 0.")
    return {d: pesos[d] / total for d in dimensiones}


# ---------------- Indicadores ----------------

def transformar(serie, transformacion):
    """log -> log1p(x) = log(1 + x), para variables muy sesgadas. Solo admite valores >= 0."""
    if transformacion == "ninguna":
        return serie.astype(float)
    if (serie.dropna() < 0).any():
        raise ValueError(f"{serie.name}: la transformación log necesita valores >= 0.")
    return np.log1p(serie.astype(float))


def winsorizar(serie, inferior=1, superior=99):
    """Recorta los valores por debajo del percentil `inferior` y por encima del `superior`."""
    if serie.notna().sum() == 0:
        return serie
    return serie.clip(serie.quantile(inferior / 100), serie.quantile(superior / 100))


def normalizar(serie, sentido="suma"):
    """Escala mín-máx de 0 a 1: (x - mín) / (máx - mín). Con sentido 'resta', 1 - eso.
    Si el indicador es constante (máx = mín) devuelve None y quien llama lo excluye."""
    minimo, maximo = serie.min(), serie.max()
    if pd.isna(minimo) or maximo == minimo:
        return None
    escala = (serie - minimo) / (maximo - minimo)
    return 1 - escala if sentido == "resta" else escala


def preparar_indicador(tabla, indicador, recorte=(1, 99)):
    """Indicador listo para puntuar (0-1, 1 = mejor) o None si es constante."""
    serie = transformar(tabla[indicador.columna], indicador.transformacion)
    serie = winsorizar(serie, *recorte)
    return normalizar(serie, indicador.sentido)


def a_nota(valor_0_1):
    """De 0-1 a la escala de 0 a 100."""
    return NOTA_MIN + (NOTA_MAX - NOTA_MIN) * valor_0_1


# ---------------- Puntuación por municipio ----------------

@dataclass
class Puntuacion:
    municipios: pd.DataFrame             # una fila por municipio
    perfil: str
    pesos: dict                          # normalizados (suman 1)
    avisos: list                         # indicadores excluidos, columnas que faltan...


def puntuar_dimensiones(tabla, config):
    """Nota (0-100 o NaN) y estado (real, estimado, sin datos) de cada dimensión.
    La nota es la media de los indicadores que tienen dato en ese municipio; sin ninguno, la
    dimensión queda "sin datos". Es "estimado" si algún indicador usado viene de otro municipio."""
    notas, estados, avisos = {}, {}, []
    for dimension, indicadores in config.indicadores.items():
        valores, marcas = [], []
        for indicador in indicadores:
            if indicador.columna not in tabla.columns:
                avisos.append(f"{dimension}: falta la columna {indicador.columna}, no se usa.")
                continue
            preparado = preparar_indicador(tabla, indicador, config.recorte_percentiles)
            if preparado is None:
                avisos.append(f"{dimension}: {indicador.columna} es constante (o no tiene datos) y no "
                              "diferencia a ningún municipio, no se usa.")
                continue
            valores.append(preparado)
            marca = tabla.get(f"estimado_{indicador.columna}")
            marca = marca.fillna(False).astype(bool) if marca is not None else pd.Series(False, tabla.index)
            marcas.append(marca & preparado.notna())
        if valores:
            media = pd.concat(valores, axis=1).mean(axis=1)          # ignora los huecos
            hay_estimado = pd.concat(marcas, axis=1).any(axis=1)
        else:
            media = pd.Series(np.nan, index=tabla.index)
            hay_estimado = pd.Series(False, index=tabla.index)
        notas[dimension] = a_nota(media)
        estados[dimension] = pd.Series(np.select([media.isna(), hay_estimado], [SIN_DATOS, ESTIMADO], REAL),
                                       index=tabla.index)
    return pd.DataFrame(notas), pd.DataFrame(estados), avisos


def calcular(tabla, config, perfil=PERFIL_EQUILIBRADO):
    """Puntuación de cada municipio con los pesos del perfil. Devuelve un objeto Puntuacion.

    Columnas: codigo_ine (y las de identificación que haya), nota, estado, motivo, ranking,
    dim_<d> (0-100), estado_<d>, aporte_<d> (suman la nota) y cobertura_real_pct /
    cobertura_estimada_pct / cobertura_sin_datos_pct (% del peso).
    """
    if "codigo_ine" not in tabla.columns:
        raise ValueError("La tabla necesita la columna codigo_ine.")
    pesos = validar_pesos(config.pesos_de(perfil), config.indicadores)
    notas, estados, avisos = puntuar_dimensiones(tabla, config)

    con_dato = notas.notna()
    peso_con_dato = sum(con_dato[d] * p for d, p in pesos.items())
    aportes = pd.DataFrame({d: notas[d] * p / peso_con_dato.where(peso_con_dato > 0)
                            for d, p in pesos.items()}).fillna(0)
    nota = aportes.sum(axis=1).where(peso_con_dato > 0)

    faltan = pd.Series([[d for d in config.criticas if not con_dato.at[i, d]] for i in tabla.index],
                       index=tabla.index)
    insuficiente = faltan.map(bool) | (peso_con_dato == 0)
    motivo = pd.Series(None, index=tabla.index, dtype=object)
    motivo[insuficiente] = faltan[insuficiente].map(
        lambda f: "Faltan datos de: " + ", ".join(f) if f else "No hay datos de ninguna dimensión con peso")

    descartado = pd.Series(False, index=tabla.index)
    for columna, texto in config.filtros.items():
        if columna not in tabla.columns:
            avisos.append(f"Filtro {columna}: la columna no está en la tabla, no se aplica.")
            continue
        cumple = tabla[columna].fillna(False).astype(bool) & ~descartado
        motivo[cumple] = texto
        descartado |= cumple

    estado = pd.Series(np.select([descartado, insuficiente], [DESCARTADO, DATOS_INSUFICIENTES], CON_NOTA),
                       index=tabla.index)
    sin_nota = estado != CON_NOTA
    nota = nota.mask(sin_nota)
    aportes = aportes.mask(sin_nota, np.nan)

    identificacion = [c for c in ("codigo_ine", "codigo_provincia", "municipio") if c in tabla.columns]
    resultado = tabla[identificacion].copy()
    resultado["perfil"] = perfil
    resultado["nota"] = nota
    resultado["estado"] = estado
    resultado["motivo"] = motivo
    resultado["ranking"] = ranking(resultado)
    for d in pesos:
        resultado[f"dim_{d}"] = notas[d]
        resultado[f"estado_{d}"] = estados[d]
        resultado[f"aporte_{d}"] = aportes[d]
    for nombre, valor in ((REAL, "real"), (ESTIMADO, "estimada"), (SIN_DATOS, "sin_datos")):
        resultado[f"cobertura_{valor}_pct"] = 100 * sum((estados[d] == nombre) * p for d, p in pesos.items())
    return Puntuacion(resultado, perfil, pesos, avisos)


def ranking(resultado):
    """Puesto de cada municipio con nota (1 = mejor). A igual nota gana el código INE más bajo."""
    con_nota = resultado[resultado["nota"].notna()]
    orden = con_nota.sort_values(["nota", "codigo_ine"], ascending=[False, True])
    puestos = pd.Series(range(1, len(orden) + 1), index=orden.index, dtype="Int64")
    return puestos.reindex(resultado.index)


def semaforo(nota, niveles=None):
    """(nombre, color hex) del semáforo para una nota. Sin nota: ("sin nota", gris)."""
    if nota is None or pd.isna(nota):
        return "sin nota", SIN_NOTA_COLOR
    niveles = niveles or SEMAFORO
    for nombre, nivel in sorted(niveles.items(), key=lambda n: -n[1]["minimo"]):
        if nota >= nivel["minimo"]:
            return nombre, nivel["color"]
    nombre, nivel = min(niveles.items(), key=lambda n: n[1]["minimo"])
    return nombre, nivel["color"]


def leyenda(niveles=None):
    """Tabla de la leyenda: color, rango de notas, significado y código de color."""
    niveles = sorted((niveles or SEMAFORO).items(), key=lambda n: -n[1]["minimo"])
    filas, techo = [], NOTA_MAX
    for i, (nombre, nivel) in enumerate(niveles):
        rango = (f"de {nivel['minimo']:g} a {techo:g}" if i == 0
                 else f"de {nivel['minimo']:g} a menos de {techo:g}")
        filas.append({"color": nombre, "rango": rango, "significado": SIGNIFICADO.get(nombre, ""),
                      "hex": nivel["color"]})
        techo = nivel["minimo"]
    filas.append({"color": "sin nota", "rango": "—", "significado": SIGNIFICADO["sin nota"],
                  "hex": SIN_NOTA_COLOR})
    return pd.DataFrame(filas)


def comparar_perfiles(tabla, config, perfiles=None, top=10):
    """Compara el ranking de cada perfil con el equilibrado: Spearman, coincidencias en el top y nº 1."""
    perfiles = perfiles or [PERFIL_EQUILIBRADO, *config.perfiles]
    base = calcular(tabla, config, PERFIL_EQUILIBRADO).municipios
    mejores_base = set(base.nsmallest(top, "ranking").index)
    filas = []
    for perfil in perfiles:
        otro = calcular(tabla, config, perfil).municipios
        mejores = otro.nsmallest(top, "ranking")
        primero = mejores.iloc[0] if len(mejores) else None
        filas.append({
            "perfil": perfil,
            "spearman_con_equilibrada": base["nota"].corr(otro["nota"], method="spearman"),
            f"coinciden_top_{top}": len(mejores_base & set(mejores.index)),
            "numero_1": None if primero is None else primero.get("municipio", primero.get("codigo_ine")),
        })
    return pd.DataFrame(filas)


# ---------------- Sitio recomendado ----------------

def distancia_km(lat1, lon1, lat2, lon2):
    """Distancia en km sobre la esfera (fórmula del haversine)."""
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * np.arcsin(np.sqrt(a))


def elegir_sitio(areas, lat_nudo=None, lon_nudo=None, superficie_minima_m2=0):
    """Polígono industrial recomendado dentro de un municipio (una fila de `areas`) o None.

    Regla: entre los polígonos con al menos `superficie_minima_m2` (la superficie del CPD de
    referencia de config.yaml), el más cercano al nudo de REE con capacidad (lo que más necesita
    un CPD es potencia). Si ninguno llega a esa superficie, se miran todos. Si no se conocen las
    coordenadas del nudo, el polígono más grande. A igual distancia o tamaño, el de más superficie
    y después el id más bajo (resultado estable)."""
    if areas is None or len(areas) == 0:
        return None
    grandes = areas[areas["superficie_m2"] >= superficie_minima_m2]
    areas = (grandes if len(grandes) else areas).copy()
    if lat_nudo is not None and lon_nudo is not None and not (pd.isna(lat_nudo) or pd.isna(lon_nudo)):
        areas["km_al_nudo"] = distancia_km(areas["lat_punto_interior"], areas["lon_punto_interior"],
                                           lat_nudo, lon_nudo)
        orden = areas.sort_values(["km_al_nudo", "superficie_m2", "id_area"], ascending=[True, False, True])
    else:
        areas["km_al_nudo"] = np.nan
        orden = areas.sort_values(["superficie_m2", "id_area"], ascending=[False, True])
    return orden.iloc[0]


def enlace_mapa(lat, lon):
    return f"https://www.google.com/maps?q={lat:.5f},{lon:.5f}"


def explicar(fila, pesos, sitio=None, top=3):
    """Frase corta de por qué se recomienda: los criterios que más aportan y los datos clave."""
    aportes = {d: fila.get(f"aporte_{d}") for d in pesos}
    mejores = sorted((d for d in aportes if pd.notna(aportes[d])), key=lambda d: -fila[f"dim_{d}"])[:top]
    partes = [f"destaca en {', '.join(f'{NOMBRES.get(d, d)} ({fila[f'dim_{d}']:.1f})' for d in mejores)}"]
    mw, km = fila.get("nudo_con_capacidad_disp_rdt_demanda_mw"), fila.get("nudo_con_capacidad_km")
    if pd.notna(mw) and pd.notna(km):
        partes.append(f"nudo {fila.get('nudo_con_capacidad_cercano')} con {mw:.0f} MW libres a {km:.1f} km")
    if pd.notna(fila.get("superficie_industrial_ha")) and fila.get("superficie_industrial_ha", 0) > 0:
        partes.append(f"{fila['superficie_industrial_ha']:.0f} ha de suelo industrial")
    if sitio is not None and pd.notna(sitio.get("km_al_nudo")):
        partes.append(f"el polígono elegido ({sitio['superficie_m2'] / 10_000:.1f} ha) está a "
                      f"{sitio['km_al_nudo']:.1f} km del nudo")
    texto = "; ".join(partes)
    return texto[:1].upper() + texto[1:] + "."


def datos_estimados_o_faltantes(fila, pesos):
    """Criterios del municipio que son estimados o no tienen datos, en texto."""
    estimados = [NOMBRES.get(d, d) for d in pesos if fila.get(f"estado_{d}") == ESTIMADO]
    sin_datos = [NOMBRES.get(d, d) for d in pesos if fila.get(f"estado_{d}") == SIN_DATOS]
    partes = []
    if estimados:
        partes.append("estimado: " + ", ".join(estimados))
    if sin_datos:
        partes.append("sin datos: " + ", ".join(sin_datos))
    return "; ".join(partes) if partes else "todos los criterios con datos propios"


# ---------------- Provincias ----------------

def por_provincia(resultado, tabla=None, areas=None, nudos=None, pesos=None, niveles=None, nombres=None,
                  superficie_minima_m2=0):
    """Una fila por provincia: nota de 0 a 100, color, municipio y sitio recomendados y por qué.

    Municipio recomendado: el de mejor nota que tiene suelo industrial registrado
    (superficie_industrial_ha > 0); si ninguno lo tiene, el de mejor nota. La nota y el color de la
    provincia son los de ese municipio (el CPD se construye en un solo sitio). También se dan la
    mejor nota de la provincia, la nota media y los recuentos.
    `tabla`: datos de entrada (indicadores) por municipio; `areas`: suelo_industrial_areas;
    `nudos`: red_electrica_nudos (coordenadas). Sin ellos, no se elige polígono.
    """
    if nombres is None:
        from src.territorio import PROVINCIAS
        nombres = {codigo: nombre for codigo, (nombre, _) in PROVINCIAS.items()}
    pesos = pesos or {c[4:]: None for c in resultado.columns if c.startswith("dim_")}
    datos = resultado.assign(codigo_provincia=resultado.get("codigo_provincia", resultado["codigo_ine"].str[:2]))
    if tabla is not None:
        extra = [c for c in tabla.columns if c not in datos.columns or c == "codigo_ine"]
        datos = datos.merge(tabla[extra], on="codigo_ine", how="left")
    if "superficie_industrial_ha" not in datos.columns:
        datos["superficie_industrial_ha"] = np.nan
    coord_nudo = {}
    if nudos is not None:
        coord_nudo = nudos.dropna(subset=["latitud", "longitud"]).drop_duplicates("nudo").set_index("nudo")[
            ["latitud", "longitud"]].to_dict("index")
    areas_por_municipio = dict(tuple(areas.groupby("codigo_ine"))) if areas is not None else {}

    filas = []
    for codigo, grupo in datos.groupby("codigo_provincia", sort=True):
        con_nota = grupo[grupo["nota"].notna()].sort_values(["nota", "codigo_ine"], ascending=[False, True])
        con_suelo = con_nota[con_nota["superficie_industrial_ha"].fillna(0) > 0]
        elegido = con_suelo.iloc[0] if len(con_suelo) else (con_nota.iloc[0] if len(con_nota) else None)
        nota = np.nan if elegido is None else elegido["nota"]
        color_nombre, color = semaforo(nota, niveles)
        fila = {
            "codigo_provincia": codigo,
            "provincia": nombres.get(codigo, codigo),
            "nota": nota,
            "semaforo": color_nombre,
            "color": color,
            "significado": SIGNIFICADO.get(color_nombre, ""),
            "codigo_ine_recomendado": None,
            "municipio_recomendado": None,
            "sitio_recomendado": None,
            "sitio_hectareas": np.nan,
            "sitio_latitud": np.nan,
            "sitio_longitud": np.nan,
            "sitio_mapa": None,
            "por_que": None,
            "datos_estimados_o_faltantes": None,
            "nota_maxima": con_nota["nota"].max() if len(con_nota) else np.nan,
            "municipio_nota_maxima": con_nota.iloc[0].get("municipio") if len(con_nota) else None,
            "nota_media": grupo["nota"].mean(),
            "n_con_nota": int(grupo["nota"].notna().sum()),
            "n_con_suelo_industrial": int((grupo["superficie_industrial_ha"].fillna(0) > 0).sum()),
            "n_descartados": int((grupo["estado"] == DESCARTADO).sum()),
            "n_datos_insuficientes": int((grupo["estado"] == DATOS_INSUFICIENTES).sum()),
        }
        if elegido is not None:
            nudo = coord_nudo.get(elegido.get("nudo_con_capacidad_cercano"), {})
            sitio = elegir_sitio(areas_por_municipio.get(elegido["codigo_ine"]),
                                 nudo.get("latitud"), nudo.get("longitud"), superficie_minima_m2)
            fila.update({
                "codigo_ine_recomendado": elegido["codigo_ine"],
                "municipio_recomendado": elegido.get("municipio"),
                "por_que": explicar(elegido, pesos, sitio),
                "datos_estimados_o_faltantes": datos_estimados_o_faltantes(elegido, pesos),
            })
            if sitio is None:
                fila["sitio_recomendado"] = ("sin polígono industrial registrado en el municipio: "
                                             "habría que buscar una parcela sobre el terreno")
            else:
                entidad = sitio.get("entidad_poblacion")
                lugar = entidad if isinstance(entidad, str) and "sin topónimo" not in entidad else "sin nombre"
                fila.update({
                    "sitio_recomendado": (f"polígono industrial {sitio['id_area']} ({lugar}), coordenadas "
                                          f"{sitio['lat_punto_interior']:.5f}, {sitio['lon_punto_interior']:.5f}"),
                    "sitio_hectareas": round(sitio["superficie_m2"] / 10_000, 1),
                    "sitio_latitud": sitio["lat_punto_interior"],
                    "sitio_longitud": sitio["lon_punto_interior"],
                    "sitio_mapa": enlace_mapa(sitio["lat_punto_interior"], sitio["lon_punto_interior"]),
                })
        if "parecido_cpd" in grupo.columns and elegido is not None:
            fila["parecido_cpd"] = elegido.get("parecido_cpd")
        filas.append(fila)
    provincias = pd.DataFrame(filas)
    orden = provincias.sort_values(["nota", "codigo_provincia"], ascending=[False, True]).index
    provincias.loc[orden, "posicion"] = range(1, len(provincias) + 1)
    provincias["posicion"] = provincias["posicion"].astype(int)
    return provincias.sort_values("posicion").reset_index(drop=True)


# ---------------- Datos reales ----------------

def rellenar_con_cercano(tabla, origen, columna):
    """Para cada municipio de `tabla`: valor de `columna` del municipio de `origen` con dato más
    cercano, nombre de ese municipio y distancia en km (vecino más cercano, k = 1)."""
    con_dato = origen.dropna(subset=[columna])
    d = distancia_km(tabla["latitud"].to_numpy()[:, None], tabla["longitud"].to_numpy()[:, None],
                     con_dato["latitud"].to_numpy()[None, :], con_dato["longitud"].to_numpy()[None, :])
    cercano = d.argmin(axis=1)
    return (con_dato[columna].to_numpy()[cercano], con_dato["municipio"].to_numpy()[cercano],
            d[np.arange(len(d)), cercano])


# Columnas que no están en tabla_integrada y se añaden desde Silver: {dataset: [columnas]}
EXTRA = {
    "aeropuertos_municipios": ["indice_accesibilidad_aerea"],
    "cpd_municipios": ["n_cpd_50km", "redes_max_50km"],
    "espacios_protegidos_municipios": ["puntuacion_ambiental", "centro_dentro_espacio"],
    "proyeccion_poblacion_municipios": ["crec_10a_pct"],
    "agua_suministro_municipios": ["pct_perdidas_reales"],
    "red_electrica_municipios": ["nudo_con_capacidad_cercano", "nudo_con_capacidad_km",
                                 "nudo_con_capacidad_disp_rdt_demanda_mw", "sistema_electrico"],
    "suelo_industrial_municipios": ["superficie_industrial_ha", "n_areas_industriales"],
}
# Solo existen para 29 municipios: el resto toma el valor del más cercano. {dataset: [columnas]}
ESTIMADOS = {"clima": ["tm_media", "dias_calor_30"], "riesgos_municipios": ["indice_riesgo"]}


def cargar_tabla():
    """tabla_integrada (Gold) + las columnas de EXTRA (Silver) + las de ESTIMADOS rellenadas con
    el municipio con dato más cercano. Marca estimado_<columna> y guarda fuente_<columna>."""
    tabla = lago.leer("tabla_integrada")
    for nombre, columnas in EXTRA.items():
        tabla = tabla.merge(lago.leer(nombre, ["codigo_ine", *columnas]), on="codigo_ine", how="left",
                            validate="one_to_one")
    coordenadas = tabla[["codigo_ine", "municipio", "latitud", "longitud"]]
    for nombre, columnas in ESTIMADOS.items():
        origen = lago.leer(nombre, ["codigo_ine", *columnas]).merge(coordenadas, on="codigo_ine")
        for columna in columnas:
            valor, municipio, km = rellenar_con_cercano(tabla, origen, columna)
            tabla[columna] = valor
            tabla[f"estimado_{columna}"] = km > KM_MISMO_MUNICIPIO
            tabla[f"fuente_{columna}"] = [f"{m} ({k:.0f} km)" for m, k in zip(municipio, km)]
    return tabla


def parecido_cpd(tabla):
    """Columna informativa (no entra en la nota): parecido de 0 a 100 con los municipios que ya
    tienen CPD, según la regresión logística de modelo_olalla.py. Cada provincia se puntúa con un
    modelo entrenado sin ella (validación cruzada por provincias), y la nota es 100 × percentil.
    Devuelve una Serie con el índice de `tabla` (vacía si falta objetivo_cpd.csv)."""
    from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict

    from src.modelos.modelo_olalla import crear_modelo
    from src.validacion_modelos import cargar_conjunto, leer_semilla, separar_xy
    try:
        datos = cargar_conjunto()
    except FileNotFoundError as error:
        warnings.warn(f"No se calcula el parecido con los CPD: {error}", UserWarning, stacklevel=2)
        return pd.Series(np.nan, index=tabla.index)
    X, y, grupos = separar_xy(datos)
    pliegues = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=leer_semilla())
    p = cross_val_predict(crear_modelo(), X, y, groups=grupos, cv=pliegues, method="predict_proba")[:, 1]
    nota = pd.Series(a_nota(pd.Series(p).rank(pct=True, method="average")).to_numpy(), index=datos["codigo_ine"])
    return tabla["codigo_ine"].map(nota)


def tabla_consola(provincias, ancho=18):
    """Versión corta de la tabla de provincias para que quepa en la consola: nº, provincia,
    nota, color, municipio y coordenadas del sitio. Los textos largos se cortan con «…»."""
    corto = lambda texto: "—" if not isinstance(texto, str) else (
        texto if len(texto) <= ancho else texto[:ancho - 1] + "…")
    coordenadas = [("—" if pd.isna(lat) else f"{lat:.5f}, {lon:.5f}")
                   for lat, lon in zip(provincias["sitio_latitud"], provincias["sitio_longitud"])]
    tabla = pd.DataFrame({
        "#": provincias["posicion"],
        "Provincia": provincias["provincia"].map(corto),
        "Nota": provincias["nota"].map(lambda x: "—" if pd.isna(x) else f"{x:.1f}"),
        "Color": provincias["semaforo"],
        "Municipio": provincias["municipio_recomendado"].map(corto),
        "Coordenadas": coordenadas,
    })
    return tabla.to_string(index=False)


def main():
    parser = argparse.ArgumentParser(description="Viabilidad de un CPD por municipio y provincia (Olalla)")
    parser.add_argument("--perfil", default=PERFIL_EQUILIBRADO, help="perfil de pesos (ver config.yaml)")
    args = parser.parse_args()
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 120)

    config = cargar_configuracion()
    try:
        tabla = cargar_tabla()
        areas = lago.leer("suelo_industrial_areas")
        nudos = lago.leer("red_electrica_nudos", ["nudo", "latitud", "longitud"])
    except FileNotFoundError as error:
        print(f"ERROR: {error}")
        return 1
    puntuacion = calcular(tabla, config, args.perfil)
    municipios = puntuacion.municipios
    municipios["parecido_cpd"] = parecido_cpd(tabla)
    fuentes = [c for c in tabla.columns if c.startswith(("estimado_", "fuente_"))]
    salida = lago.ruta(NOMBRE_MUNICIPIOS, lago.Capa.GOLD)
    municipios.join(tabla[fuentes]).to_parquet(salida, index=False)

    with open(RUTA_CONFIG, encoding="utf-8") as f:
        superficie_cpd = yaml.safe_load(f)["cpd_referencia"]["superficie_m2"]
    provincias = por_provincia(municipios, tabla, areas, nudos, puntuacion.pesos, config.semaforo,
                               superficie_minima_m2=superficie_cpd)
    salida_provincias = lago.ruta(NOMBRE_PROVINCIAS, lago.Capa.GOLD)
    provincias.to_parquet(salida_provincias, index=False)
    provincias.to_csv(salida_provincias.with_suffix(".csv"), index=False, encoding="utf-8-sig")

    print(f"Perfil: {args.perfil} · {len(municipios)} municipios -> {salida.relative_to(RAIZ)}")
    print("Pesos:", ", ".join(f"{NOMBRES[d]} {p:.0%}" for d, p in puntuacion.pesos.items()))
    print(municipios["estado"].value_counts().to_string())
    con_nota = municipios["nota"].dropna()
    print(f"Nota: mínima {con_nota.min():.2f} · mediana {con_nota.median():.2f} · máxima {con_nota.max():.2f}")
    for aviso in puntuacion.avisos:
        print(f"  AVISO {aviso}")
    print("\nLeyenda:")
    print(leyenda(config.semaforo).to_string(index=False))
    print(f"\nProvincias -> {salida_provincias.relative_to(RAIZ)} (y .csv)")
    print(provincias["semaforo"].value_counts().to_string())
    print(tabla_consola(provincias))
    print("(el polígono, el porqué y el enlace al mapa de cada provincia están en el CSV)")
    print("\nDatos que faltan en todo el análisis:")
    for criterio, texto in DATOS_QUE_FALTAN.items():
        print(f"  - {criterio}: {texto}")
    print("\nComparación de perfiles:")
    print(comparar_perfiles(tabla, config).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
