"""Variable objetivo y estrategia de validación comunes para los modelos de ML (issue #58).

Cada miembro del equipo entrena su propio modelo (issue #59) y al final se elige el mejor.
Para que la comparación sea justa, todos usan desde aquí lo mismo:

  1. Variable objetivo `tiene_cpd`: 1 si el municipio tiene al menos un CPD registrado
     (PeeringDB + OpenStreetMap, ver src/cpd_existentes.py), 0 si no tiene ninguno.
     Cada CPD se asigna al municipio cuyo término municipal (límites oficiales del IGN)
     contiene sus coordenadas. Varios CPD en un municipio dan una sola etiqueta 1.
  2. Conjunto de datos: la tabla integrada (Gold) más el objetivo, sin las variables que
     filtrarían la respuesta (fuga de información o "data leakage"): número de CPD,
     distancias a CPD, la nota de viabilidad (su dimensión de telecomunicaciones usa
     n_cpd_50km), etc.
  3. División entrenamiento / prueba por provincias (validación por grupos): una provincia
     entera está o en entrenamiento o en prueba, nunca en los dos. Es estratificada
     (proporción parecida de municipios con CPD) y usa la semilla de config/config.yaml.
  4. Validación cruzada por provincias (5 pliegues) dentro del entrenamiento.
  5. Las mismas métricas para todos los modelos: evaluar_modelo(modelo, datos).

Uso (desde la raíz del proyecto):
    python -m src.validacion_modelos     # crea data/processed/objetivo_cpd.csv y muestra el
                                         # diagnóstico del objetivo, la división y la línea base

    from src.validacion_modelos import cargar_conjunto, evaluar_modelo, resumir_resultados
    datos = cargar_conjunto()
    resultados = evaluar_modelo(mi_pipeline, datos, nombre="random_forest")
    print(resumir_resultados(resultados))

El modelo que se pase a evaluar_modelo debe ser un estimador de scikit-learn con
predict_proba. Si necesita imputar o escalar, hay que pasarlo como Pipeline: así el
preprocesado se ajusta solo con los datos de entrenamiento de cada pliegue.
"""
import re
import sys
import unicodedata
import warnings
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.base import BaseEstimator, ClassifierMixin, clone
from sklearn.dummy import DummyClassifier
from sklearn.metrics import (average_precision_score, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold

try:                                    # python -m src.validacion_modelos / tests
    from src.cpd_existentes import haversine_km
    from src.lago import carpeta_trabajo, leer
    from src.municipios_limites import (ARCHIVO_MUNICIPIOS, ETIQUETA_UNIDAD, MUNICIPIO, NS,
                                        RUTA_ZIP, puntos, tipo_recinto)
except ModuleNotFoundError as error:    # python src/validacion_modelos.py
    if error.name != "src":
        raise
    from cpd_existentes import haversine_km
    from lago import carpeta_trabajo, leer
    from municipios_limites import (ARCHIVO_MUNICIPIOS, ETIQUETA_UNIDAD, MUNICIPIO, NS,
                                    RUTA_ZIP, puntos, tipo_recinto)

# ---------------- Configuración ----------------
RAIZ = Path(__file__).resolve().parents[1]
RUTA_CONFIG = RAIZ / "config" / "config.yaml"
NOMBRE_OBJETIVO = "objetivo_cpd.csv"        # en data/processed/

CLAVE = "codigo_ine"                        # una fila por municipio (5 cifras)
GRUPO = "codigo_provincia"                  # grupos de la validación (2 cifras)
OBJETIVO = "tiene_cpd"

# Columnas que identifican el municipio pero no describen sus condiciones. Las coordenadas
# se quitan para que el modelo aprenda de las condiciones del territorio y no "dónde están"
# los CPD que ya existen (y porque la validación es por provincias).
IDENTIFICADORES = ["codigo_ine", "codigo_provincia", "municipio", "latitud", "longitud"]

# Variables con fuga: se calculan a partir de los propios CPD o de la nota de viabilidad.
COLUMNAS_FUGA = {
    "cpd_mas_cercano", "dist_cpd_km", "n_cpd_10km", "redes_max_10km", "n_cpd_50km",
    "redes_max_50km", "n_hiperescala_50km", "n_cpd", "ids_cpd", "metodo_asignacion",
    "nota", "ranking", "puntuacion", "perfil", "estado", "motivo",
}
PATRONES_FUGA = [r"cpd", r"hiperescala", r"^(dim|aporte|estado)_"]

FRACCION_PRUEBA = 0.2          # 1 de cada 5 grupos de StratifiedGroupKFold
N_PLIEGUES = 5                 # validación cruzada dentro del entrenamiento
MIN_POR_CLASE = 5              # mínimo de municipios de cada clase en cada conjunto evaluado
UMBRAL = 0.5                   # probabilidad a partir de la que se predice "tiene CPD"

METRICAS = ["precision", "exhaustividad", "f1", "auc_pr", "auc_roc", "precision_en_k"]


def leer_semilla(ruta: str | Path = RUTA_CONFIG) -> int:
    """Semilla común del proyecto (clave `semilla` de config/config.yaml)."""
    with Path(ruta).open(encoding="utf-8") as archivo:
        configuracion = yaml.safe_load(archivo) or {}
    semilla = configuracion.get("semilla")
    if isinstance(semilla, bool) or not isinstance(semilla, int):
        raise ValueError(f"'semilla' debe ser un número entero en {ruta} (hay {semilla!r})")
    return semilla


# ---------------- Asignación de cada CPD a su municipio ----------------

def punto_en_anillo(lat, lon, anillo) -> np.ndarray:
    """True para cada punto dentro del anillo (matriz N x 2 de lat, lon).

    Método del rayo: desde el punto se traza una línea hacia el este y se cuentan los
    lados del contorno que cruza. Si son impares, el punto está dentro."""
    lat = np.asarray(lat, dtype=float)[:, None]
    lon = np.asarray(lon, dtype=float)[:, None]
    y1, x1 = anillo[:, 0], anillo[:, 1]
    y2, x2 = np.roll(y1, 1), np.roll(x1, 1)
    cruza = (y1 > lat) != (y2 > lat)
    with np.errstate(divide="ignore", invalid="ignore"):
        x_corte = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
    return (cruza & (lon < x_corte)).sum(axis=1) % 2 == 1


def recorrer_municipios_ign(ruta_zip: str | Path = RAIZ / RUTA_ZIP):
    """Recorre los recintos municipales del GML del IGN sin cargarlo entero en memoria.
    Devuelve (codigo_ine, [(exterior, [huecos]), ...]) por municipio. Los condominios y
    territorios sin código INE se saltan."""
    with zipfile.ZipFile(ruta_zip) as z, z.open(ARCHIVO_MUNICIPIOS) as gml:
        raiz = None
        for evento, elemento in ET.iterparse(gml, events=("start", "end")):
            raiz = elemento if raiz is None else raiz
            if evento != "end" or elemento.tag != ETIQUETA_UNIDAD:
                continue
            codigo = (elemento.findtext("au:nationalCode", namespaces=NS) or "").strip()
            nivel = elemento.findtext("au:nationalLevelName/gmd:LocalisedCharacterString",
                                      namespaces=NS)
            if len(codigo) == 11 and tipo_recinto(codigo, nivel) == MUNICIPIO:
                contexto = f"recinto {codigo}"
                poligonos = []
                for poligono in elemento.findall(".//gml:Polygon", NS):
                    exterior = puntos(poligono.find("gml:exterior//gml:posList", NS), contexto)
                    huecos = [puntos(h, contexto)
                              for h in poligono.findall("gml:interior//gml:posList", NS)]
                    poligonos.append((exterior, huecos))
                yield codigo[-5:], poligonos
            raiz.clear()                        # libera lo ya procesado


def asignar_por_poligono(lat, lon, recintos) -> np.ndarray:
    """Código INE del municipio que contiene cada punto (None si no cae en ninguno).
    `recintos` es un iterable de (codigo_ine, [(exterior, [huecos]), ...])."""
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    codigos = np.full(len(lat), None, dtype=object)
    for codigo, poligonos in recintos:
        for exterior, huecos in poligonos:
            # Primero la caja que rodea el polígono: descarta casi todos los puntos rápido
            caja = (pd.isna(codigos)
                    & (lat >= exterior[:, 0].min()) & (lat <= exterior[:, 0].max())
                    & (lon >= exterior[:, 1].min()) & (lon <= exterior[:, 1].max()))
            if not caja.any():
                continue
            indices = np.flatnonzero(caja)
            dentro = punto_en_anillo(lat[indices], lon[indices], exterior)
            for hueco in huecos:
                dentro &= ~punto_en_anillo(lat[indices], lon[indices], hueco)
            codigos[indices[dentro]] = codigo
    return codigos


def normalizar_nombre(texto) -> str:
    """Minúsculas y sin tildes, para comparar nombres de ciudad y de municipio."""
    texto = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in texto if not unicodedata.combining(c)).lower().strip()


def codigo_por_nombre(ciudades, municipios) -> list:
    """Código INE del municipio con ese nombre, solo si hay uno (los nombres bilingües
    como «Elx/Elche» valen por cualquiera de sus partes). Si no, None."""
    indice = {}
    for codigo, nombre in zip(municipios[CLAVE], municipios["municipio"]):
        for parte in {nombre, *str(nombre).split("/")}:
            indice.setdefault(normalizar_nombre(parte), set()).add(codigo)
    resultado = []
    for ciudad in ciudades:
        candidatos = indice.get(normalizar_nombre(ciudad), set()) if pd.notna(ciudad) else set()
        resultado.append(next(iter(candidatos)) if len(candidatos) == 1 else None)
    return resultado


def asignar_cpd_a_municipios(cpd: pd.DataFrame, municipios: pd.DataFrame,
                             recintos) -> pd.DataFrame:
    """Añade a cada CPD su `codigo_ine` y cómo se ha asignado (`metodo_asignacion`):

      - poligono_ign:          sus coordenadas caen dentro del término municipal.
      - centroide_mas_cercano: tiene coordenadas pero no caen en ningún término (en la
                               costa, por ejemplo): municipio con el centro más cercano.
      - nombre_ciudad:         no tiene coordenadas; su ciudad coincide con el nombre de
                               un único municipio.
      - sin_asignar:           no se puede asignar. No cuenta para el objetivo.
    """
    res = cpd.copy()
    res[CLAVE] = pd.Series(pd.NA, index=res.index, dtype="string")
    res["metodo_asignacion"] = "sin_asignar"
    validos = set(municipios[CLAVE])

    con_coord = res["latitud"].notna() & res["longitud"].notna()
    if con_coord.any():
        filas = res.index[con_coord]
        codigos = asignar_por_poligono(res.loc[filas, "latitud"], res.loc[filas, "longitud"],
                                       recintos)
        encontrados = np.array([c in validos for c in codigos])
        res.loc[filas[encontrados], CLAVE] = codigos[encontrados]
        res.loc[filas[encontrados], "metodo_asignacion"] = "poligono_ign"

        resto = filas[~encontrados]
        if len(resto):
            dist = haversine_km(res.loc[resto, "latitud"].to_numpy()[:, None],
                                res.loc[resto, "longitud"].to_numpy()[:, None],
                                municipios["latitud"].to_numpy()[None, :],
                                municipios["longitud"].to_numpy()[None, :])
            res.loc[resto, CLAVE] = municipios[CLAVE].to_numpy()[dist.argmin(axis=1)]
            res.loc[resto, "metodo_asignacion"] = "centroide_mas_cercano"

    sin_coord = res.index[~con_coord]
    if len(sin_coord):
        codigos = codigo_por_nombre(res.loc[sin_coord, "ciudad"], municipios)
        for fila, codigo in zip(sin_coord, codigos):
            if codigo is not None:
                res.loc[fila, CLAVE] = codigo
                res.loc[fila, "metodo_asignacion"] = "nombre_ciudad"
    return res


# ---------------- Objetivo y conjunto de datos ----------------

def comprobar_codigos(tabla: pd.DataFrame, nombre: str) -> None:
    """El código INE debe existir, tener 5 cifras y no repetirse."""
    if CLAVE not in tabla.columns:
        raise ValueError(f"{nombre}: falta la columna {CLAVE}")
    codigos = tabla[CLAVE]
    mal_escritos = codigos.isna() | ~codigos.astype("string").str.fullmatch(r"\d{5}").fillna(False)
    if mal_escritos.any():
        raise ValueError(f"{nombre}: {int(mal_escritos.sum())} códigos INE vacíos o sin 5 cifras, "
                         f"p. ej. {codigos[mal_escritos].head(3).tolist()}")
    repetidos = codigos[codigos.duplicated()]
    if len(repetidos):
        raise ValueError(f"{nombre}: códigos INE repetidos: {sorted(set(repetidos))[:5]}")


def construir_objetivo(asignados: pd.DataFrame, municipios: pd.DataFrame) -> pd.DataFrame:
    """Una fila por municipio de la lista maestra: tiene_cpd (0/1), n_cpd e ids_cpd.
    Varios CPD en el mismo municipio dan una sola etiqueta 1."""
    comprobar_codigos(municipios, "municipios")
    con_municipio = asignados.dropna(subset=[CLAVE])
    desconocidos = set(con_municipio[CLAVE]) - set(municipios[CLAVE])
    if desconocidos:
        raise ValueError(f"CPD asignados a códigos que no están en la lista maestra: "
                         f"{sorted(desconocidos)[:5]}")
    por_municipio = con_municipio.groupby(CLAVE).agg(
        n_cpd=("id_cpd", "size"),
        ids_cpd=("id_cpd", lambda ids: "; ".join(sorted(ids))),
    ).reset_index()
    objetivo = municipios[[CLAVE]].merge(por_municipio, on=CLAVE, how="left")
    objetivo["n_cpd"] = objetivo["n_cpd"].fillna(0).astype(int)
    objetivo[OBJETIVO] = (objetivo["n_cpd"] > 0).astype(int)
    return objetivo[[CLAVE, OBJETIVO, "n_cpd", "ids_cpd"]]


def columnas_con_fuga(columnas) -> list[str]:
    """Columnas que dejarían ver la respuesta al modelo (no pueden ser predictores)."""
    return [c for c in columnas
            if c in COLUMNAS_FUGA or any(re.search(p, c) for p in PATRONES_FUGA)]


def preparar_conjunto(indicadores: pd.DataFrame, objetivo: pd.DataFrame) -> pd.DataFrame:
    """Une los indicadores municipales con el objetivo y quita las variables con fuga."""
    comprobar_codigos(indicadores, "indicadores")
    comprobar_codigos(objetivo, "objetivo")
    sin_objetivo = set(indicadores[CLAVE]) - set(objetivo[CLAVE])
    sin_indicadores = set(objetivo[CLAVE]) - set(indicadores[CLAVE])
    if sin_objetivo or sin_indicadores:
        raise ValueError(f"Los códigos no coinciden: {len(sin_objetivo)} municipios sin objetivo "
                         f"(p. ej. {sorted(sin_objetivo)[:3]}) y {len(sin_indicadores)} sin "
                         f"indicadores (p. ej. {sorted(sin_indicadores)[:3]})")

    fuga = columnas_con_fuga(indicadores.columns)
    datos = indicadores.drop(columns=fuga).merge(
        objetivo[[CLAVE, OBJETIVO]], on=CLAVE, how="inner", validate="one_to_one")

    provincia = datos[CLAVE].str[:2]
    if GRUPO not in datos.columns:
        datos.insert(1, GRUPO, provincia)
    elif (datos[GRUPO].astype("string") != provincia).any():
        raise ValueError(f"{GRUPO} no coincide con las 2 primeras cifras de {CLAVE}")
    datos[OBJETIVO] = datos[OBJETIVO].astype(int)
    return datos.sort_values(CLAVE).reset_index(drop=True)


def cargar_conjunto(ruta_objetivo: str | Path | None = None) -> pd.DataFrame:
    """Tabla integrada (Gold) + objetivo_cpd.csv, listos para separar_xy y dividir."""
    ruta_objetivo = Path(ruta_objetivo or carpeta_trabajo() / NOMBRE_OBJETIVO)
    if not ruta_objetivo.exists():
        raise FileNotFoundError(f"No existe {ruta_objetivo}. Créalo con: "
                                "python -m src.validacion_modelos")
    objetivo = pd.read_csv(ruta_objetivo, dtype={CLAVE: str}, encoding="utf-8-sig")
    return preparar_conjunto(leer("tabla_integrada"), objetivo)


def predictores(datos: pd.DataFrame) -> list[str]:
    """Columnas numéricas que pueden usarse como predictores (sin identificadores,
    objetivo ni variables con fuga)."""
    excluidas = set(IDENTIFICADORES) | {OBJETIVO} | set(columnas_con_fuga(datos.columns))
    return [c for c in datos.columns
            if c not in excluidas and pd.api.types.is_numeric_dtype(datos[c])]


def separar_xy(datos: pd.DataFrame, columnas: list[str] | None = None):
    """(X, y, grupos). Con `columnas` se usan solo esas; deben existir y no tener fuga."""
    columnas = predictores(datos) if columnas is None else list(columnas)
    faltan = [c for c in columnas if c not in datos.columns]
    if faltan:
        raise ValueError(f"Faltan columnas en el conjunto de datos: {faltan}")
    fuga = columnas_con_fuga(columnas) + [c for c in columnas if c in (OBJETIVO, CLAVE, GRUPO)]
    if fuga:
        raise ValueError(f"Estas columnas no pueden ser predictores (fuga del objetivo o "
                         f"identificadores): {fuga}")
    if not columnas:
        raise ValueError("No hay ninguna columna predictora")
    return datos[columnas], datos[OBJETIVO].to_numpy(dtype=int), datos[GRUPO].to_numpy()


def resumen_objetivo(datos: pd.DataFrame) -> dict:
    """Desbalance de clases y concentración geográfica de los municipios con CPD."""
    y = datos[OBJETIVO]
    positivos = int(y.sum())
    por_provincia = datos.loc[y == 1, GRUPO].value_counts()
    return {
        "municipios": len(datos),
        "con_cpd": positivos,
        "sin_cpd": len(datos) - positivos,
        "prevalencia_pct": round(100 * positivos / len(datos), 3),
        "sin_cpd_por_cada_con_cpd": round((len(datos) - positivos) / positivos, 1) if positivos else None,
        "provincias": datos[GRUPO].nunique(),
        "provincias_con_cpd": len(por_provincia),
        "provincia_con_mas_cpd": por_provincia.index[0] if positivos else None,
        "cuota_provincia_con_mas_cpd_pct": round(100 * por_provincia.iloc[0] / positivos, 1) if positivos else None,
        "cuota_2_primeras_provincias_pct": round(100 * por_provincia.iloc[:2].sum() / positivos, 1) if positivos else None,
    }


# ---------------- División y comprobaciones ----------------

@dataclass
class Division:
    """Índices (posiciones de fila en `datos`) de cada conjunto."""
    semilla: int
    entrenamiento: np.ndarray
    prueba: np.ndarray
    pliegues: list = field(default_factory=list)    # [(entrenamiento, validacion), ...]


def comprobar_clases(y, nombre: str, minimo: int = MIN_POR_CLASE) -> None:
    """Error claro si un conjunto tiene una sola clase o muy pocos ejemplos de alguna."""
    y = np.asarray(y, dtype=int)
    for clase in (0, 1):                # primero el caso más grave: falta una clase entera
        if not (y == clase).any():
            raise ValueError(f"{nombre}: solo contiene la clase {1 - clase} ({len(y)} municipios, "
                             f"ninguno de la clase {clase}). No se puede evaluar.")
    for clase in (0, 1):
        n = int((y == clase).sum())
        if n < minimo:
            raise ValueError(f"{nombre}: solo {n} municipios de la clase {clase} "
                             f"(mínimo {minimo}). La evaluación no sería fiable.")


def comprobar_sin_solapamiento(claves_a, claves_b, nombre: str) -> None:
    """Error si dos conjuntos comparten algún municipio o provincia."""
    comunes = set(claves_a) & set(claves_b)
    if comunes:
        raise ValueError(f"{nombre}: {len(comunes)} claves en los dos conjuntos, "
                         f"p. ej. {sorted(comunes)[:3]}")


def dividir(datos: pd.DataFrame, semilla: int | None = None, n_pliegues: int = N_PLIEGUES,
            minimo: int = MIN_POR_CLASE) -> Division:
    """División por provincias, estratificada y reproducible:
    prueba (aprox. el 20 % de las provincias) y n_pliegues de validación cruzada dentro
    del entrenamiento. Comprueba las clases y que no se repitan municipios ni provincias."""
    semilla = leer_semilla() if semilla is None else semilla
    y = datos[OBJETIVO].to_numpy(dtype=int)
    grupos = datos[GRUPO].to_numpy()
    claves = datos[CLAVE].to_numpy()
    vacio = np.zeros((len(datos), 1))

    externa = StratifiedGroupKFold(n_splits=round(1 / FRACCION_PRUEBA), shuffle=True,
                                   random_state=semilla)
    entrenamiento, prueba = next(externa.split(vacio, y, grupos))
    comprobar_sin_solapamiento(claves[entrenamiento], claves[prueba], "entrenamiento/prueba (municipios)")
    comprobar_sin_solapamiento(grupos[entrenamiento], grupos[prueba], "entrenamiento/prueba (provincias)")
    comprobar_clases(y[entrenamiento], "entrenamiento", minimo)
    comprobar_clases(y[prueba], "prueba", minimo)

    interna = StratifiedGroupKFold(n_splits=n_pliegues, shuffle=True, random_state=semilla)
    pliegues = []
    for i, (ent, val) in enumerate(interna.split(vacio[entrenamiento], y[entrenamiento],
                                                 grupos[entrenamiento]), start=1):
        ent, val = entrenamiento[ent], entrenamiento[val]       # posiciones en `datos`
        comprobar_sin_solapamiento(claves[ent], claves[val], f"pliegue {i} (municipios)")
        comprobar_sin_solapamiento(grupos[ent], grupos[val], f"pliegue {i} (provincias)")
        comprobar_clases(y[val], f"validación {i}", minimo)
        comprobar_clases(y[ent], f"entrenamiento del pliegue {i}", minimo)
        pliegues.append((ent, val))
    return Division(semilla, entrenamiento, prueba, pliegues)


def describir_division(datos: pd.DataFrame, division: Division) -> pd.DataFrame:
    """Municipios, clases y provincias de cada conjunto (para documentar la división)."""
    conjuntos = [("entrenamiento", division.entrenamiento), ("prueba", division.prueba)]
    conjuntos += [(f"validacion_{i}", val) for i, (_, val) in enumerate(division.pliegues, start=1)]
    filas = []
    for nombre, indices in conjuntos:
        parte = datos.iloc[indices]
        filas.append({
            "conjunto": nombre,
            "municipios": len(parte),
            "con_cpd": int(parte[OBJETIVO].sum()),
            "sin_cpd": int((parte[OBJETIVO] == 0).sum()),
            "prevalencia_pct": round(100 * parte[OBJETIVO].mean(), 3),
            "provincias": parte[GRUPO].nunique(),
            "provincias_con_cpd": parte.loc[parte[OBJETIVO] == 1, GRUPO].nunique(),
        })
    return pd.DataFrame(filas)


# ---------------- Métricas y evaluación ----------------

def calcular_metricas(y_real, probabilidad, umbral: float = UMBRAL) -> dict:
    """Métricas comunes para la clase positiva (municipio con CPD).

    - precision:      de los municipios que el modelo marca con CPD, cuántos lo tienen.
    - exhaustividad:  de los municipios con CPD, cuántos encuentra (recall, sensibilidad).
    - f1:             media armónica de las dos anteriores.
    - auc_pr:         área bajo la curva precisión-exhaustividad (average precision). Con
                      clases desbalanceadas es la principal; un modelo al azar saca la prevalencia.
    - auc_roc:        área bajo la curva ROC. Al azar = 0,5.
    - precision_en_k: precisión entre los k municipios con más probabilidad, con k = número
                      de municipios con CPD del conjunto (útil porque el resultado es un ranking).
    precision, exhaustividad y f1 dependen del umbral; auc_pr, auc_roc y precision_en_k no.
    """
    y_real = np.asarray(y_real, dtype=int)
    probabilidad = np.asarray(probabilidad, dtype=float)
    if len(np.unique(y_real)) < 2:
        raise ValueError("El conjunto evaluado tiene una sola clase: auc_pr y auc_roc no "
                         "están definidas.")
    prediccion = (probabilidad >= umbral).astype(int)
    if prediccion.sum() == 0:
        warnings.warn(f"El modelo no predice ningún municipio con CPD (umbral {umbral}): "
                      "precision y f1 valen 0.", UserWarning, stacklevel=2)
    k = int(y_real.sum())
    mejores = np.argsort(-probabilidad, kind="stable")[:k]
    return {
        "municipios": len(y_real),
        "con_cpd": k,
        "predichos_con_cpd": int(prediccion.sum()),
        "precision": precision_score(y_real, prediccion, zero_division=0),
        "exhaustividad": recall_score(y_real, prediccion, zero_division=0),
        "f1": f1_score(y_real, prediccion, zero_division=0),
        "auc_pr": average_precision_score(y_real, probabilidad),
        "auc_roc": roc_auc_score(y_real, probabilidad),
        "precision_en_k": y_real[mejores].mean(),
    }


def probabilidad_positiva(modelo, X) -> np.ndarray:
    """Probabilidad de la clase 1 según un modelo ya entrenado."""
    if not hasattr(modelo, "predict_proba"):
        raise TypeError(f"{type(modelo).__name__} no tiene predict_proba")
    clases = list(modelo.classes_)
    if 1 not in clases:
        raise ValueError("El modelo se entrenó sin ningún municipio con CPD")
    return modelo.predict_proba(X)[:, clases.index(1)]


def evaluar_modelo(modelo, datos: pd.DataFrame, nombre: str | None = None,
                   columnas: list[str] | None = None, division: Division | None = None,
                   semilla: int | None = None, umbral: float = UMBRAL) -> pd.DataFrame:
    """Evalúa cualquier modelo exactamente igual: entrena una copia nueva (clone) en cada
    pliegue de validación cruzada y otra con todo el entrenamiento para la prueba.
    Devuelve una fila por conjunto evaluado con las métricas de calcular_metricas."""
    X, y, _ = separar_xy(datos, columnas)
    division = division or dividir(datos, semilla)
    nombre = nombre or type(modelo).__name__
    evaluaciones = [(f"validacion_{i}", ent, val)
                    for i, (ent, val) in enumerate(division.pliegues, start=1)]
    evaluaciones.append(("prueba", division.entrenamiento, division.prueba))
    filas = []
    for conjunto, ent, ev in evaluaciones:
        ajustado = clone(modelo).fit(X.iloc[ent], y[ent])
        metricas = calcular_metricas(y[ev], probabilidad_positiva(ajustado, X.iloc[ev]), umbral)
        filas.append({"modelo": nombre, "conjunto": conjunto, "semilla": division.semilla,
                      "n_predictores": X.shape[1], **metricas})
    return pd.DataFrame(filas)


def resumir_resultados(resultados: pd.DataFrame) -> pd.DataFrame:
    """Por modelo: media y desviación de la validación cruzada y resultado en prueba."""
    validacion = resultados[resultados["conjunto"].str.startswith("validacion")]
    resumen = validacion.groupby("modelo")[METRICAS].agg(["mean", "std"])
    resumen.columns = [f"{m}_val_{'media' if a == 'mean' else 'desv'}" for m, a in resumen.columns]
    prueba = resultados[resultados["conjunto"] == "prueba"].set_index("modelo")[METRICAS]
    return resumen.join(prueba.add_suffix("_prueba")).round(4)


# ---------------- Líneas base ----------------

class ClasificadorPorVariable(ClassifierMixin, BaseEstimator):
    """Línea base de una sola variable: cuanto mayor es `columna`, más probable el CPD.
    La "probabilidad" es el percentil del valor dentro del entrenamiento (vacío = 0).
    Solo sirve para comparar rankings (auc_pr, auc_roc, precision_en_k), no para el umbral."""

    def __init__(self, columna: str = "poblacion"):
        self.columna = columna

    def fit(self, X, y):
        if self.columna not in X.columns:
            raise ValueError(f"Falta la columna {self.columna}")
        self.classes_ = np.unique(y)
        self.referencia_ = np.sort(X[self.columna].dropna().to_numpy(dtype=float))
        return self

    def predict_proba(self, X):
        valores = X[self.columna].to_numpy(dtype=float)
        p = np.searchsorted(self.referencia_, valores, side="right") / max(len(self.referencia_), 1)
        p = np.where(np.isnan(valores), 0.0, p)
        return np.column_stack([1 - p, p])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= UMBRAL).astype(int)


def lineas_base() -> dict:
    """Modelos mínimos que cualquier modelo del equipo tiene que superar."""
    return {
        "base_proporcion": DummyClassifier(strategy="prior"),
        "base_poblacion": ClasificadorPorVariable("poblacion"),
    }


# ---------------- Programa ----------------

def main() -> int:
    pd.set_option("display.width", 200)
    cpd = leer("cpd_existentes")
    municipios = leer("municipios", [CLAVE, "municipio", "latitud", "longitud"])
    print(f"Asignando {len(cpd)} CPD a su término municipal (límites del IGN, tarda un poco) ...")
    asignados = asignar_cpd_a_municipios(cpd, municipios, recorrer_municipios_ign())
    print(asignados["metodo_asignacion"].value_counts().to_string())
    revisar = asignados[asignados["metodo_asignacion"] != "poligono_ign"]
    if len(revisar):
        print("\nCPD que no se asignan por polígono (revisar):")
        print(revisar[["id_cpd", "nombre", "ciudad", "metodo_asignacion", CLAVE]].to_string(index=False))

    objetivo = construir_objetivo(asignados, municipios)
    salida = carpeta_trabajo() / NOMBRE_OBJETIVO
    objetivo.to_csv(salida, index=False, encoding="utf-8-sig")
    print(f"\nMunicipios con más de un CPD: {int((objetivo['n_cpd'] > 1).sum())} "
          f"(cuentan como una sola etiqueta 1)")
    print(f"Guardado: {salida}")

    datos = preparar_conjunto(leer("tabla_integrada"), objetivo)
    print("\nResumen del objetivo:")
    for clave, valor in resumen_objetivo(datos).items():
        print(f"  {clave}: {valor}")
    print(f"\nPredictores ({len(predictores(datos))}): {predictores(datos)}")

    division = dividir(datos)
    print(f"\nDivisión por provincias (semilla {division.semilla}):")
    print(describir_division(datos, division).to_string(index=False))
    print(f"Provincias de prueba: {sorted(set(datos.iloc[division.prueba][GRUPO]))}")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)    # la base de proporción no predice positivos
        resultados = pd.concat([evaluar_modelo(m, datos, nombre=n, division=division)
                                for n, m in lineas_base().items()], ignore_index=True)
    print("\nLíneas base:")
    print(resumir_resultados(resultados).T.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
