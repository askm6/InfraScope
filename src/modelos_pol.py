"""Clasificador de municipios parecidos a los que ya tienen un CPD (issues #58 y #59, versión de Pol).

La versión del grupo irá en src/modelos.py (ahora vacío).

#58 · Qué se predice: si un municipio tiene algún CPD de los 88 que ya existen en España. Cada CPD se
asigna al municipio cuyo contorno lo contiene (y, si cae fuera de todos por la simplificación de la
costa, al más cercano). Varios CPD en un municipio son una sola etiqueta. No entran las variables que
salen de los propios CPD (FUGAS): darían la respuesta.

#59 · Cómo se aprende: reparto 60/20/20 al azar pero estratificado (las tres partes con la misma
proporción de municipios con CPD) y sin municipios repetidos. El entrenamiento ajusta el modelo y su
preprocesado; la validación elige el candidato (PR-AUC) y el umbral (el de mejor F1); la prueba da la
nota final. Los candidatos llevan su autor (lista CANDIDATOS) para que cada persona del grupo pueda
añadir los suyos.

Uso (desde la raíz del proyecto):
    python -m src.modelos_pol     # -> data/modelos/clasificador_pol.* y data/gold/probabilidad_cpd_pol.parquet
"""
import hashlib
import json
import sys
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[1]
GEOMETRIA = RAIZ / "data" / "gold" / "cuadro_mandos" / "municipios_geometria.parquet"
CARPETA_MODELOS = RAIZ / "data" / "modelos"
SALIDA_PROBABILIDAD = RAIZ / "data" / "gold" / "probabilidad_cpd_pol.parquet"

REPARTO = (0.6, 0.2, 0.2)
MIN_POSITIVOS = 5                  # menos no deja positivos en entrenamiento, validación y prueba
REPETICIONES_IMPORTANCIA = 10

# Variables que salen de los CPD que ya existen (o la posición exacta): darían la respuesta
FUGAS = ("cpd_mas_cercano", "dist_cpd_km", "n_cpd_10km", "n_cpd_50km", "redes_max_10km", "redes_max_50km",
         "n_hiperescala_50km", "latitud", "longitud")
PREFIJOS_FUGA = ("cpd_", "dist_cpd", "n_cpd", "redes_", "n_hiperescala")

VARIABLES = ["superficie_km2", "poblacion", "densidad", "crec_10a_pct", "renta_persona", "tasa_paro_aprox",
             "porcentaje_trabaja_fuera_municipio", "renovable_pct", "autoabastecimiento_pct",
             "exportacion_neta_mwh_estimada", "coste_unitario_eur_m3", "pct_perdidas_reales", "tm_media",
             "dias_calor_30", "indice_riesgo", "aeropuerto_km", "indice_accesibilidad_aerea", "dist_min_km",
             "area_protegida_10km_ha", "puntuacion_ambiental",
             # Área metropolitana (solo con la población y la posición de los municipios, nada de los CPD)
             "poblacion_50km", "dist_ciudad_grande_km"]

PLIEGUES = 5                          # validación cruzada en el 80 % de entrenamiento + validación
RADIO_METROPOLITANO_KM = 50
HABITANTES_CIUDAD_GRANDE = 100_000
RADIO_TIERRA_KM = 6371.0
BLOQUE = 500                          # municipios por bloque al calcular distancias (para no llenar la memoria)


def _semilla():
    with open(RAIZ / "config" / "config.yaml", encoding="utf-8") as archivo:
        return int(yaml.safe_load(archivo)["semilla"])


SEMILLA = _semilla()


def variables_sin_fugas(columnas):
    return [c for c in columnas if c not in FUGAS and not c.startswith(PREFIJOS_FUGA)]


# ---------------- #58: de los CPD a la etiqueta de cada municipio ----------------

def _en_anillo(x, y, anillo):
    """Regla del rayo: un punto está dentro si una semirrecta hacia la derecha corta el borde un número
    impar de veces."""
    x1, y1 = anillo[:, 0], anillo[:, 1]
    x2, y2 = np.roll(x1, -1), np.roll(y1, -1)
    cruza = (y1 > y) != (y2 > y)
    corte = x1 + (y - y1) * (x2 - x1) / np.where(y2 != y1, y2 - y1, 1.0)
    return bool(np.count_nonzero(cruza & (x < corte)) % 2)


def dentro(x, y, anillos):
    """¿Está (x, y) dentro del polígono? anillos[0] es el borde y los demás, huecos."""
    exterior, *huecos = anillos
    return _en_anillo(x, y, np.asarray(exterior, float)) and not any(_en_anillo(x, y, np.asarray(h, float))
                                                                     for h in huecos)


def _por_nombre(ciudad, referencia):
    """Código del municipio que se llama como la ciudad (sin distinguir mayúsculas), si hay uno solo."""
    if not isinstance(ciudad, str) or "municipio" not in referencia:
        return None
    iguales = referencia.loc[referencia["municipio"].str.casefold() == ciudad.casefold(), "codigo_ine"]
    return iguales.iloc[0] if len(iguales) == 1 else None


def asignar_cpd(cpd, contornos, referencia):
    """Municipio de cada CPD (`metodo`): el que lo contiene («contorno»); si no lo contiene ninguno, el de
    punto de referencia más cercano («cercania»); sin coordenadas, el que se llama como su ciudad
    («nombre»); y si tampoco, ninguno («sin_ubicacion», no cuenta para la etiqueta)."""
    piezas = [(codigo, [np.asarray(anillo, float) for anillo in poligono])
              for codigo, poligono in zip(contornos["codigo_ine"], contornos["contorno"])]
    cajas = np.array([[p[1][0][:, 0].min(), p[1][0][:, 1].min(), p[1][0][:, 0].max(), p[1][0][:, 1].max()]
                      for p in piezas])
    ciudades = cpd["ciudad"] if "ciudad" in cpd else pd.Series(None, index=cpd.index)
    filas = []
    for id_cpd, x, y, ciudad in zip(cpd["id_cpd"], cpd["longitud"], cpd["latitud"], ciudades):
        if not (np.isfinite(x) and np.isfinite(y)):
            codigo = _por_nombre(ciudad, referencia)
            metodo = "nombre" if codigo is not None else "sin_ubicacion"
        else:
            posibles = np.flatnonzero((cajas[:, 0] <= x) & (x <= cajas[:, 2]) & (cajas[:, 1] <= y) & (y <= cajas[:, 3]))
            codigo = next((piezas[i][0] for i in posibles if dentro(x, y, piezas[i][1])), None)
            metodo = "contorno"
            if codigo is None:
                distancia = ((referencia["longitud"] - x) * np.cos(np.radians(y))) ** 2 + (referencia["latitud"] - y) ** 2
                codigo, metodo = referencia["codigo_ine"].iloc[int(np.nanargmin(distancia.to_numpy()))], "cercania"
        filas.append({"id_cpd": id_cpd, "codigo_ine": codigo, "metodo": metodo, "por_cercania": metodo == "cercania"})
    return pd.DataFrame(filas)


def _distancias_km(lat1, lon1, lat2, lon2):
    """Distancia por la superficie de la Tierra (fórmula del haversine), en km."""
    lat1, lon1, lat2, lon2 = (np.radians(v) for v in (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_KM * np.arcsin(np.sqrt(a))


def contexto_metropolitano(tabla, radio_km=RADIO_METROPOLITANO_KM, ciudad_grande=HABITANTES_CIUDAD_GRANDE):
    """Dos variables del área metropolitana de cada municipio, calculadas solo con la población y la posición:
    la población que vive a menos de `radio_km` (él incluido) y la distancia a la ciudad de más de
    `ciudad_grande` habitantes más cercana (0 si lo es). Los CPD van donde hay área metropolitana."""
    lat, lon = tabla["latitud"].to_numpy(float), tabla["longitud"].to_numpy(float)
    poblacion = tabla["poblacion"].fillna(0).to_numpy(float)
    grandes = poblacion >= ciudad_grande
    cercana, distancia = np.zeros(len(tabla)), np.full(len(tabla), np.nan)
    for inicio in range(0, len(tabla), BLOQUE):
        trozo = slice(inicio, inicio + BLOQUE)
        d = _distancias_km(lat[trozo, None], lon[trozo, None], lat[None, :], lon[None, :])
        cercana[trozo] = np.where(d <= radio_km, poblacion[None, :], 0).sum(axis=1)
        if grandes.any():
            distancia[trozo] = d[:, grandes].min(axis=1)
    return pd.DataFrame({"poblacion_50km": cercana, "dist_ciudad_grande_km": np.round(distancia, 1)},
                        index=tabla.index)


def etiquetar(codigos, asignados):
    """1 si el municipio tiene al menos un CPD (varios CPD en un municipio son una sola etiqueta)."""
    return codigos.isin(set(asignados["codigo_ine"].dropna())).astype(int)


def repartir(datos, etiqueta, reparto=REPARTO, semilla=SEMILLA):
    """Entrenamiento, validación y prueba estratificados, sin municipios repetidos. Cada parte es una
    pareja (datos, etiqueta)."""
    from sklearn.model_selection import train_test_split
    positivos = int(etiqueta.sum())
    if positivos < MIN_POSITIVOS:
        raise ValueError(f"Solo hay {positivos} positivos: hacen falta al menos {MIN_POSITIVOS} para que haya "
                         "en entrenamiento, validación y prueba.")
    entrena, resto, y_entrena, y_resto = train_test_split(datos, etiqueta, train_size=reparto[0], stratify=etiqueta,
                                                          random_state=semilla)
    valida, prueba, y_valida, y_prueba = train_test_split(resto, y_resto, train_size=reparto[1] / (1 - reparto[0]),
                                                          stratify=y_resto, random_state=semilla)
    partes = [(entrena, y_entrena), (valida, y_valida), (prueba, y_prueba)]
    for nombre, (_, y) in zip(("entrenamiento", "validación", "prueba"), partes):
        if y.nunique() < 2:
            raise ValueError(f"La parte de {nombre} solo tiene una clase: no se puede evaluar.")
    return partes


# ---------------- #59: candidatos, métricas y evaluación ----------------

@dataclass(frozen=True)
class Candidato:
    nombre: str
    autor: str
    crear: Callable
    equilibrado: bool = True      # se entrena con las clases equilibradas (su probabilidad sale inflada)


def _log_con_signo(x):
    return np.sign(x) * np.log1p(np.abs(x))


def _referencia():
    from sklearn.dummy import DummyClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    return Pipeline([("imputar", SimpleImputer(strategy="median")), ("modelo", DummyClassifier(strategy="prior"))])


def _regresion_logistica(regularizacion=1.0):
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import FunctionTransformer, StandardScaler
    return Pipeline([("imputar", SimpleImputer(strategy="median")), ("log", FunctionTransformer(_log_con_signo)),
                     ("escalar", StandardScaler()),
                     ("modelo", LogisticRegression(C=regularizacion, class_weight="balanced", max_iter=2000))])


def _random_forest(hoja_minima=2, variables_por_corte="sqrt"):
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    return Pipeline([("imputar", SimpleImputer(strategy="median")),
                     ("modelo", RandomForestClassifier(n_estimators=500, min_samples_leaf=hoja_minima,
                                                       max_features=variables_por_corte,
                                                       class_weight="balanced_subsample", random_state=SEMILLA,
                                                       n_jobs=-1))])


def _gradient_boosting(profundidad=3, aprendizaje=0.05, iteraciones=300):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    return Pipeline([("imputar", SimpleImputer(strategy="median")),
                     ("modelo", HistGradientBoostingClassifier(max_depth=profundidad, learning_rate=aprendizaje,
                                                               max_iter=iteraciones,
                                                               class_weight="balanced", random_state=SEMILLA))])


CANDIDATOS = [
    Candidato("referencia", "referencia", _referencia, equilibrado=False),
    Candidato("regresion_logistica", "Pol", _regresion_logistica),
    Candidato("regresion_logistica_suave", "Pol", partial(_regresion_logistica, regularizacion=0.1)),
    Candidato("random_forest", "Pol", _random_forest),
    Candidato("random_forest_hojas_5", "Pol", partial(_random_forest, hoja_minima=5, variables_por_corte=0.5)),
    Candidato("gradient_boosting", "Pol", _gradient_boosting),
    Candidato("gradient_boosting_lento", "Pol", partial(_gradient_boosting, profundidad=2, aprendizaje=0.03,
                                                         iteraciones=500)),
]


def metricas(y, probabilidad, umbral):
    """PR-AUC, ROC-AUC, precisión, recall y F1 con un umbral, con avisos si algo no se puede calcular."""
    from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
    y, probabilidad = np.asarray(y), np.asarray(probabilidad, float)
    prevision = (probabilidad >= umbral).astype(int)
    avisos = []
    if prevision.sum() == 0:
        avisos.append(f"El modelo no da ningún positivo con el umbral {umbral:.3f}.")
    una_clase = len(np.unique(y)) < 2
    if una_clase:
        avisos.append("Solo hay una clase: el PR-AUC y el ROC-AUC no se pueden calcular.")
    return {"pr_auc": None if una_clase else float(average_precision_score(y, probabilidad)),
            "roc_auc": None if una_clase else float(roc_auc_score(y, probabilidad)),
            "precision": float(precision_score(y, prevision, zero_division=0)),
            "recall": float(recall_score(y, prevision, zero_division=0)),
            "f1": float(f1_score(y, prevision, zero_division=0)),
            "positivos_previstos": int(prevision.sum()), "avisos": avisos}


def corregir_equilibrado(probabilidad, prevalencia):
    """Entrenar con las clases equilibradas es como fingir que la mitad de los municipios tiene CPD, y la
    probabilidad sale inflada. Se devuelve a la proporción real (corrección de la probabilidad a priori):
    no cambia el orden ni el PR-AUC ni el ROC-AUC, solo hace creíble el porcentaje."""
    p = np.clip(np.asarray(probabilidad, float), 1e-9, 1 - 1e-9)
    razon = p / (1 - p) * prevalencia / (1 - prevalencia)
    return razon / (1 + razon)


def aciertos_en_los_primeros(y, probabilidad, cuantos):
    """De los `cuantos` municipios con más probabilidad, cuántos tienen CPD de verdad (la medida más fácil de
    entender: si el modelo señala 10 sitios, en cuántos acierta)."""
    orden = np.argsort(-np.asarray(probabilidad, float), kind="stable")[:cuantos]
    return int(np.asarray(y)[orden].sum())


def _mejor_umbral(y, probabilidad):
    """El umbral con mejor F1 en validación."""
    from sklearn.metrics import precision_recall_curve
    precision, recall, umbrales = precision_recall_curve(y, probabilidad)
    f1 = np.where(precision + recall > 0, 2 * precision * recall / np.maximum(precision + recall, 1e-12), 0)[:-1]
    return float(umbrales[int(np.argmax(f1))]) if len(umbrales) else 0.5


def validacion_cruzada(x, y, candidato, pliegues=PLIEGUES, semilla=SEMILLA):
    """Probabilidad de cada fila predicha por un modelo que NO la ha visto: los datos se parten en
    `pliegues` partes estratificadas y cada parte la predice un modelo entrenado con las demás. Con tan pocos
    positivos, elegir con 5 partes es mucho más fiable que con una sola validación."""
    from sklearn.model_selection import StratifiedKFold
    fuera = np.full(len(x), np.nan)
    for entrena, valida in StratifiedKFold(n_splits=pliegues, shuffle=True, random_state=semilla).split(x, y):
        modelo = candidato.crear().fit(x.iloc[entrena], y.iloc[entrena])
        fuera[valida] = modelo.predict_proba(x.iloc[valida])[:, 1]
    return fuera, pliegues


def evaluar(datos, etiqueta, candidatos=CANDIDATOS):
    """Cada candidato se valida con validación cruzada en 5 partes dentro del 80 % de entrenamiento +
    validación; se elige el de mejor PR-AUC y el umbral con mejor F1. La nota final es la prueba (el 20 %
    que no se ha tocado), con el candidato entrenado con todo ese 80 %. Devuelve la tabla, el modelo final
    (el elegido entrenado con todos los datos), la probabilidad de cada municipio y la importancia de cada
    variable."""
    from sklearn.inspection import permutation_importance
    faltan = [v for v in VARIABLES if v not in datos]
    if faltan:
        raise ValueError(f"Faltan variables en los datos: {', '.join(faltan)}.")
    (entrena, y_entrena), (valida, y_valida), (prueba, y_prueba) = repartir(datos, etiqueta)
    desarrollo, y_desarrollo = pd.concat([entrena, valida]), pd.concat([y_entrena, y_valida])
    filas = []
    for candidato in candidatos:
        fuera, pliegues = validacion_cruzada(desarrollo[VARIABLES], y_desarrollo, candidato)
        umbral = _mejor_umbral(y_desarrollo, fuera)
        val = metricas(y_desarrollo, fuera, umbral)
        modelo = candidato.crear().fit(desarrollo[VARIABLES], y_desarrollo)
        pru = metricas(y_prueba, modelo.predict_proba(prueba[VARIABLES])[:, 1], umbral)
        filas.append({"candidato": candidato.nombre, "autor": candidato.autor, "umbral": round(umbral, 4),
                      "n_pliegues": pliegues, "aciertos_10_validacion": aciertos_en_los_primeros(y_desarrollo, fuera, 10),
                      "aciertos_50_validacion": aciertos_en_los_primeros(y_desarrollo, fuera, 50),
                      "aciertos_10_prueba": aciertos_en_los_primeros(y_prueba, modelo.predict_proba(prueba[VARIABLES])[:, 1], 10),
                      **{f"{k}_validacion": v for k, v in val.items() if k != "avisos"},
                      **{f"{k}_prueba": v for k, v in pru.items() if k != "avisos"},
                      "avisos": " ".join(val["avisos"] + pru["avisos"])})
    tabla = pd.DataFrame(filas)
    tabla["elegido"] = tabla.index == tabla["pr_auc_validacion"].idxmax()
    elegido = next(c for c in candidatos if c.nombre == tabla.loc[tabla["elegido"], "candidato"].iloc[0])
    # Importancia: el elegido entrenado con el 60 % y medido en el 20 % de validación (datos que no ha visto)
    importancia = permutation_importance(elegido.crear().fit(entrena[VARIABLES], y_entrena), valida[VARIABLES],
                                         y_valida, scoring="average_precision", n_repeats=REPETICIONES_IMPORTANCIA,
                                         random_state=SEMILLA)
    importancias = pd.DataFrame({"variable": VARIABLES, "importancia": importancia.importances_mean})
    final = elegido.crear().fit(datos[VARIABLES], etiqueta)
    bruta = final.predict_proba(datos[VARIABLES])[:, 1]
    if elegido.equilibrado:
        bruta = corregir_equilibrado(bruta, float(etiqueta.mean()))
    probabilidades = pd.Series(bruta, index=datos.index, name="probabilidad_cpd")
    return {"tabla": tabla, "modelo": final, "elegido": elegido, "probabilidades": probabilidades,
            "importancias": importancias.sort_values("importancia", ascending=False, ignore_index=True),
            "tamanos": (len(entrena), len(valida), len(prueba)),
            "positivos": (int(y_entrena.sum()), int(y_valida.sum()), int(y_prueba.sum()))}


# ---------------- Datos reales ----------------

def preparar():
    """Los 8.132 municipios con sus variables, su etiqueta y la asignación de los 88 CPD."""
    from src import lago
    from src.cuadro_mandos.preparar_datos import anadir_estimados, tabla_base
    if not GEOMETRIA.exists():
        raise FileNotFoundError(f"No existe {GEOMETRIA.relative_to(RAIZ)}: python -m src.cuadro_mandos.preparar_datos")
    tabla = anadir_estimados(tabla_base())
    tabla = tabla.assign(densidad=tabla["poblacion"] / tabla["superficie_km2"])
    tabla = tabla.join(contexto_metropolitano(tabla))
    contornos = pd.read_parquet(GEOMETRIA)
    contornos = contornos.assign(contorno=[[np.stack(anillo) for anillo in poligono] for poligono in contornos["contorno"]])
    asignados = asignar_cpd(lago.leer("cpd_existentes"), contornos, tabla[["codigo_ine", "municipio", "longitud", "latitud"]])
    return tabla, etiquetar(tabla["codigo_ine"], asignados), asignados


def _huella(ruta):
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()[:12]


def main():
    import joblib
    datos, etiqueta, asignados = preparar()
    resultado = evaluar(datos, etiqueta)
    CARPETA_MODELOS.mkdir(parents=True, exist_ok=True)
    joblib.dump(resultado["modelo"], CARPETA_MODELOS / "clasificador_pol.joblib")
    tabla = resultado["tabla"]
    resumen = {"candidato": resultado["elegido"].nombre, "variables": VARIABLES, "semilla": SEMILLA,
               "reparto": REPARTO, "tamanos": resultado["tamanos"], "positivos": resultado["positivos"],
               "datos_tabla_integrada": _huella(RAIZ / "data" / "gold" / "tabla_integrada.parquet"),
               "cpd_por_cercania": int(asignados["por_cercania"].sum()),
               "metricas": json.loads(tabla.to_json(orient="records")),
               "importancias": json.loads(resultado["importancias"].to_json(orient="records"))}
    (CARPETA_MODELOS / "clasificador_pol.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")
    datos[["codigo_ine"]].assign(probabilidad_cpd=resultado["probabilidades"].round(4), tiene_cpd=etiqueta).to_parquet(
        SALIDA_PROBABILIDAD, index=False)
    print(tabla[["candidato", "autor", "pr_auc_validacion", "pr_auc_prueba", "roc_auc_prueba", "f1_prueba",
                 "elegido"]].round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
