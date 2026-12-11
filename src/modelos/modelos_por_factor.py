"""Modelos por factor (issue #115).

Un modelo de regresión logística por cada factor (cada uno en src/modelos/factores/) de InfraScope (energía, agua, clima,
telecomunicaciones, suelo y riesgos, transporte y socioeconómico). Cada modelo usa SOLO las
variables de su factor para predecir si un municipio tiene CPD (`tiene_cpd`), de modo que se
vea cuánto "sabe" cada factor por sí solo sobre la idoneidad.

Método (el mismo criterio que el experimento E2 del equipo):
  - Partición 80 % entrenamiento / 20 % prueba agrupada por provincia (ninguna provincia
    aparece en los dos lados) y estratificada por `tiene_cpd`, con la semilla común.
  - El 20 % de prueba se usa una sola vez, para la cifra final.
  - Métrica principal: AUC-PR (hay pocos positivos). También AUC-ROC.
  - Margen de error por remuestreo (bootstrap) sobre la prueba, porque hay pocos positivos.

Uso (desde la raíz del proyecto):
    python -m src.modelos.modelos_por_factor
"""
import argparse
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[2]
SALIDA = RAIZ / "data" / "gold" / "modelos_por_factor.csv"

PROPORCION_PRUEBA = 0.20
REMUESTREOS = 1000

# Cada factor vive en su propio archivo: src/modelos/factores/<factor>.py
ORDEN = ["energia", "agua", "clima", "telecomunicaciones", "suelo_y_riesgos", "transporte",
         "socioeconomico"]


def _cargar_factores():
    """Lee COLUMNAS y AVISO de cada módulo de factores/. Devuelve ({factor: columnas}, {factor: aviso})."""
    from importlib import import_module
    modulos = {f: import_module(f"src.modelos.factores.{f}") for f in ORDEN}
    return ({f: m.COLUMNAS for f, m in modulos.items()},
            {f: m.AVISO for f, m in modulos.items() if m.AVISO})


FACTORES, AVISOS = {}, {}


def _modelo():
    """Regresión logística con las clases equilibradas, estandarizando y rellenando nulos."""
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                         LogisticRegression(class_weight="balanced", max_iter=1000))


def _log_si_sesgada(X):
    """log1p en las columnas positivas y muy sesgadas (asimetría > 2), como en la puntuación."""
    X = X.copy()
    for columna in X.columns:
        serie = X[columna]
        if serie.min() >= 0 and serie.skew() > 2:
            X[columna] = np.log1p(serie)
    return X


def dividir_80_20(y, grupos, semilla):
    """Devuelve (índices de entrenamiento, índices de prueba): 80/20 agrupado por provincia.
    Se toma 1 de cada 5 pliegues de un StratifiedGroupKFold(5): 20 % de prueba."""
    from sklearn.model_selection import StratifiedGroupKFold
    pliegues = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=semilla)
    return next(pliegues.split(np.zeros(len(y)), y, grupos))


def _margen_bootstrap(y, p, semilla, remuestreos=REMUESTREOS):
    """Intervalo del 95 % del AUC-PR remuestreando la prueba."""
    from sklearn.metrics import average_precision_score
    rng = np.random.default_rng(semilla)
    y, p = np.asarray(y), np.asarray(p)
    valores = []
    for _ in range(remuestreos):
        idx = rng.integers(0, len(y), len(y))
        if y[idx].sum() == 0:
            continue
        valores.append(average_precision_score(y[idx], p[idx]))
    if not valores:
        return np.nan, np.nan
    return tuple(np.percentile(valores, [2.5, 97.5]))


def evaluar_factor(nombre, columnas, tabla, y, grupos, entrenamiento, prueba, semilla):
    """Entrena con el 80 % y mide en el 20 %. Devuelve un diccionario con la fila de resultados."""
    from sklearn.metrics import average_precision_score, roc_auc_score
    presentes = [c for c in columnas if c in tabla.columns and tabla[c].notna().any()]
    fila = {"factor": nombre, "variables_usadas": ", ".join(presentes),
            "variables_sin_datos": ", ".join(c for c in columnas if c not in presentes),
            "aviso": AVISOS.get(nombre, "")}
    if not presentes:
        return {**fila, "auc_pr": np.nan, "auc_roc": np.nan, "auc_pr_ic95_inf": np.nan,
                "auc_pr_ic95_sup": np.nan, "coeficientes": ""}
    X = _log_si_sesgada(tabla[presentes])
    modelo = _modelo().fit(X.iloc[entrenamiento], y.iloc[entrenamiento])
    p = modelo.predict_proba(X.iloc[prueba])[:, 1]
    y_prueba = y.iloc[prueba]
    inf, sup = _margen_bootstrap(y_prueba, p, semilla)
    coef = modelo[-1].coef_[0]
    return {**fila,
            "auc_pr": average_precision_score(y_prueba, p),
            "auc_roc": roc_auc_score(y_prueba, p),
            "auc_pr_ic95_inf": inf, "auc_pr_ic95_sup": sup,
            "coeficientes": "; ".join(f"{c}={v:+.2f}" for c, v in zip(presentes, coef))}


def _idoneidad_de_prueba(tabla):
    """Notas de idoneidad (sin entrenamiento) alineadas con las filas de `tabla`, más la nota global equilibrada
    (media de los 7 factores con los pesos de config.yaml, renormalizados entre los factores con nota)."""
    from src.modelos.viabilidad_olalla import cargar_configuracion, cargar_tabla
    from src.validacion_modelos import cargar_conjunto
    base = cargar_tabla().drop_duplicates("codigo_ine").reset_index(drop=True)
    notas = notas_idoneidad(base).set_index(base["codigo_ine"].astype(str))
    notas = notas.reindex(cargar_conjunto()["codigo_ine"].astype(str)).reset_index(drop=True)
    pesos = pd.Series({f: cargar_configuracion().pesos[f] for f in ORDEN})
    columnas = [f"nota_{f}" for f in ORDEN]
    disponible = notas[columnas].notna() * pesos.to_numpy()
    notas["nota_global"] = (notas[columnas].fillna(0) * pesos.to_numpy()).sum(axis=1) / disponible.sum(axis=1)
    return notas


def _medir(y_prueba, puntos, semilla):
    """AUC-PR, AUC-ROC y margen bootstrap del 95 % de unas puntuaciones en la prueba."""
    from sklearn.metrics import average_precision_score, roc_auc_score
    inf, sup = _margen_bootstrap(y_prueba, puntos, semilla)
    return (average_precision_score(y_prueba, puntos), roc_auc_score(y_prueba, puntos), inf, sup)


def comparar_factores(tabla, y, grupos, semilla):
    """Una fila por factor, ordenada por AUC-PR del modelo aprendido, más la nota global equilibrada.

    Mismo 20 % de prueba para los dos tipos de nota: el modelo de aprendizaje («parecido a los CPD», entrenado
    solo con el 80 %) y la idoneidad (reglas sin entrenamiento, columnas *_idoneidad)."""
    entrenamiento, prueba = dividir_80_20(y, grupos, semilla)
    if not FACTORES:
        FACTORES.update(_cargar_factores()[0])
        AVISOS.update(_cargar_factores()[1])
    filas = [evaluar_factor(n, c, tabla, y, grupos, entrenamiento, prueba, semilla)
             for n, c in FACTORES.items()]
    idoneidad = _idoneidad_de_prueba(tabla).iloc[prueba]
    y_prueba = y.iloc[prueba]
    filas.append({"factor": "nota_global", "aviso": "media de los 7 factores con los pesos de config.yaml"})
    for fila in filas:
        columna = fila["factor"] if fila["factor"] == "nota_global" else f"nota_{fila['factor']}"
        medidas = (_medir(y_prueba, idoneidad[columna].fillna(idoneidad[columna].median()), semilla)
                   if idoneidad[columna].notna().any() else (np.nan,) * 4)
        fila.update(zip(("auc_pr_idoneidad", "auc_roc_idoneidad", "auc_pr_idoneidad_ic95_inf",
                         "auc_pr_idoneidad_ic95_sup"), medidas))
    resultado = pd.DataFrame(filas)
    # Línea base: puntuar solo con la población («donde hay mucha gente, hay CPD»), con la misma partición
    poblacion = np.log1p(tabla["poblacion"].fillna(tabla["poblacion"].median())).iloc[prueba]
    base_pr, base_roc, base_inf, base_sup = _medir(y_prueba, poblacion, semilla)
    for sufijo in ("", "_idoneidad"):
        resultado[f"mejora_pr{sufijo}_sobre_base"] = resultado[f"auc_pr{sufijo}"] - base_pr
    resultado.loc[resultado["factor"] == "nota_global", "mejora_pr_sobre_base"] = np.nan   # el global no es un modelo aprendido
    resultado = pd.concat([resultado[~resultado["factor"].isin(["nota_global"])].sort_values("auc_pr", ascending=False),
                           resultado[resultado["factor"] == "nota_global"],
                           pd.DataFrame([{"factor": "base_poblacion", "aviso": "solo la población (log), sin entrenar",
                                          "auc_pr": base_pr, "auc_roc": base_roc, "auc_pr_ic95_inf": base_inf,
                                          "auc_pr_ic95_sup": base_sup}])], ignore_index=True)
    resultado.attrs["positivos_prueba"] = int(y_prueba.sum())
    resultado.attrs["municipios_prueba"] = len(prueba)
    resultado.attrs["azar"] = float(y_prueba.mean())     # AUC-PR de un modelo al azar
    return resultado


def notas_por_factor(tabla, y, grupos, semilla):
    """Nota de 0 a 100 de cada municipio en cada factor.

    Cada municipio se puntúa con un modelo entrenado SIN su provincia (validación cruzada por
    provincias, como parecido_cpd), para que la nota no sea trampa. La nota es 100 × percentil de la
    probabilidad. Devuelve un DataFrame con una columna `nota_<factor>` por factor (NaN si el factor
    no tiene datos)."""
    from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
    if not FACTORES:
        FACTORES.update(_cargar_factores()[0])
    pliegues = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=semilla)
    notas = {}
    for factor, columnas in FACTORES.items():
        presentes = [c for c in columnas if c in tabla.columns and tabla[c].notna().any()]
        if not presentes:
            notas[f"nota_{factor}"] = np.nan
            continue
        X = _log_si_sesgada(tabla[presentes])
        p = cross_val_predict(_modelo(), X, y, groups=grupos, cv=pliegues, method="predict_proba")[:, 1]
        notas[f"nota_{factor}"] = pd.Series(p).rank(pct=True, method="average").to_numpy() * 100
    return pd.DataFrame(notas)


RUTA_NOTAS = RAIZ / "data" / "gold" / "notas_factores.csv"

# Indicadores de IDONEIDAD de cada factor: (columna, sentido, transformación). «suma»: más es mejor;
# «resta»: más es peor. Los mismos criterios físicos que config/config.yaml (sección viabilidad_olalla), salvo
# `transporte`, `socioeconomico`, la densidad, el estrés hídrico y la sequía histórica, que se añaden aquí.
INDICADORES = {
    "energia": [("nudo_con_capacidad_disp_rdt_demanda_mw", "suma", "log"), ("nudo_con_capacidad_km", "resta", "log"),
                ("renovable_pct", "suma", "ninguna"), ("autoabastecimiento_pct", "suma", "log")],
    "agua": [("coste_unitario_eur_m3", "resta", "ninguna"), ("pct_perdidas_reales", "resta", "ninguna"),
             ("estres_hidrico_pct", "resta", "ninguna"), ("sequia_historica_pct", "resta", "ninguna")],
    "clima": [("tm_media", "resta", "ninguna"), ("dias_calor_30", "resta", "ninguna")],
    "telecomunicaciones": [("n_cpd_50km", "suma", "log"), ("redes_max_50km", "suma", "log")],
    "suelo_y_riesgos": [("indice_riesgo", "resta", "ninguna"), ("superficie_km2", "suma", "log")],
    "transporte": [("indice_accesibilidad_aerea", "suma", "ninguna")],
    "socioeconomico": [("poblacion", "suma", "log"), ("densidad_hab_km2", "suma", "log"), ("crec_10a_pct", "suma", "ninguna"),
                       ("tasa_paro_aprox", "suma", "ninguna"), ("porcentaje_trabaja_fuera_municipio", "suma", "ninguna")],
}


SEMANAS_ESTRES = 4       # el estrés hídrico mira el llenado medio de las últimas 4 semanas con dato
ANIOS_SEQUIA = 5         # la sequía histórica mira los últimos 5 años de la serie


def agua_por_cuenca(codigos):
    """Estrés hídrico y sequía histórica de la cuenca de cada municipio (más es peor). Devuelve un DataFrame con
    `estres_hidrico_pct` y `sequia_historica_pct`, alineado por posición con `codigos`.

    Cuenca: la de mayor solape de data/processed/cuencas_municipios.csv. Serie: llenado semanal de los embalses de
    cada cuenca (data/raw/agua, la misma que usa la ficha de la web).
      - estrés hídrico (%) = 100 - llenado medio de las últimas SEMANAS_ESTRES semanas de la serie.
      - sequía histórica (%) = % de semanas de los últimos ANIOS_SEQUIA años en que el llenado estuvo por debajo de
        la media histórica de esa misma semana del año (la media de toda la serie).
    Sin esos archivos o sin cuenca, NaN (no se inventa nada)."""
    vacio = pd.DataFrame(np.nan, index=range(len(codigos)), columns=["estres_hidrico_pct", "sequia_historica_pct"])
    ruta_cuencas = RAIZ / "data" / "processed" / "cuencas_municipios.csv"
    ruta_embalses = RAIZ / "data" / "raw" / "agua" / "embalses_semanal_2016_2026.csv"
    if not (ruta_cuencas.exists() and ruta_embalses.exists()):
        return vacio
    from src import agua
    serie = agua.resumen_cuencas(agua.calcular(agua.limpiar(agua.cargar_datos(ruta_embalses)))).dropna(subset=["llenado_pct"])
    serie = serie.sort_values("fecha")
    media_semana = serie.groupby(["cuenca", "semana"])["llenado_pct"].transform("mean")
    reciente = serie["fecha"] >= serie["fecha"].max() - pd.DateOffset(years=ANIOS_SEQUIA)
    sequia = (serie["llenado_pct"] < media_semana)[reciente].groupby(serie.loc[reciente, "cuenca"]).mean() * 100
    estres = 100 - serie.groupby("cuenca")["llenado_pct"].apply(lambda s: s.tail(SEMANAS_ESTRES).mean())
    cuencas = (pd.read_csv(ruta_cuencas, dtype={"codigo_ine": str}).sort_values("porcentaje_solape", ascending=False)
               .drop_duplicates("codigo_ine").set_index("codigo_ine")["cuenca"])
    cuenca = pd.Series(list(codigos)).astype(str).str.zfill(5).map(cuencas)
    return pd.DataFrame({"estres_hidrico_pct": cuenca.map(estres), "sequia_historica_pct": cuenca.map(sequia)})


def con_derivadas(tabla):
    """Añade a la tabla de variables las columnas derivadas: densidad_hab_km2 (habitantes por km², vacía si falta
    la población o la superficie es nula o 0) y, de agua_por_cuenca, estres_hidrico_pct y sequia_historica_pct."""
    superficie = tabla["superficie_km2"].where(tabla["superficie_km2"] > 0)
    agua_cuenca = agua_por_cuenca(tabla["codigo_ine"]).set_axis(tabla.index)
    return tabla.assign(densidad_hab_km2=tabla["poblacion"] / superficie, **agua_cuenca)


def notas_idoneidad(tabla):
    """Nota de 0 a 100 de cada municipio en cada factor por IDONEIDAD real (issue #115): media de sus
    indicadores, cada uno con su sentido (viabilidad_olalla.preparar_indicador: log si está muy sesgado,
    recorte de extremos 1-99 y escala mín-máx; con «resta» se invierte). Solo cuentan los indicadores con
    dato; si no hay ninguno, NaN. Devuelve un DataFrame con `nota_<factor>`, con el mismo índice que `tabla`."""
    from src.modelos.viabilidad_olalla import Indicador, preparar_indicador
    tabla = con_derivadas(tabla)
    notas = {}
    for factor, indicadores in INDICADORES.items():
        valores = []
        for columna, sentido, transformacion in indicadores:
            if columna in tabla.columns and tabla[columna].notna().any():
                valor = preparar_indicador(tabla, Indicador(columna, sentido, transformacion))
                if valor is not None:                      # un indicador constante no diferencia a nadie
                    valores.append(valor)
        notas[f"nota_{factor}"] = pd.concat(valores, axis=1).mean(axis=1) * 100 if valores else np.nan
    return pd.DataFrame(notas, index=tabla.index)


def generar_notas(ruta=RUTA_NOTAS):
    """Guarda codigo_ine, municipio, codigo_provincia, las 7 notas de idoneidad `nota_<factor>` (0-100, las que
    lee la web) y, aparte, `parecido_<factor>`: lo que se parece el municipio a los que ya tienen CPD según
    el modelo de aprendizaje automático de ese factor (0-100)."""
    from src.modelos.viabilidad_olalla import cargar_tabla
    from src.validacion_modelos import cargar_conjunto
    warnings.filterwarnings("ignore", category=UserWarning)
    tabla, y, grupos, semilla = cargar_datos()
    datos = cargar_conjunto()
    base = cargar_tabla().drop_duplicates("codigo_ine").reset_index(drop=True)
    idoneidad = pd.concat([base[["codigo_ine", "municipio", "codigo_provincia"]], notas_idoneidad(base)], axis=1)
    parecido = notas_por_factor(tabla, y, grupos, semilla).rename(columns=lambda c: c.replace("nota_", "parecido_"))
    parecido = pd.concat([datos[["codigo_ine"]].reset_index(drop=True), parecido], axis=1)
    resultado = idoneidad.merge(parecido, on="codigo_ine", how="left")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    resultado.to_csv(ruta, index=False, encoding="utf-8-sig")
    return resultado


def cargar_datos():
    """Tabla de variables (la de la puntuación) alineada con la etiqueta y la provincia.
    Reutiliza lo de modelo_olalla/validacion_modelos para no duplicar criterios."""
    from src.modelos.viabilidad_olalla import cargar_tabla
    from src.validacion_modelos import cargar_conjunto, leer_semilla, separar_xy
    datos = cargar_conjunto()
    _, y, grupos = separar_xy(datos)
    variables = cargar_tabla().set_index("codigo_ine")
    tabla = con_derivadas(variables.reindex(datos["codigo_ine"].to_numpy()).rename_axis("codigo_ine").reset_index())
    return (tabla, pd.Series(np.asarray(y)), pd.Series(np.asarray(grupos)), leer_semilla())


def ejecutar_factor(factor, columnas):
    """Entrena y evalúa un solo factor (lo usan los módulos de factores/)."""
    warnings.filterwarnings("ignore", category=UserWarning)
    if not AVISOS:
        AVISOS.update(_cargar_factores()[1])
    tabla, y, grupos, semilla = cargar_datos()
    entrenamiento, prueba = dividir_80_20(y, grupos, semilla)
    fila = evaluar_factor(factor, columnas, tabla, y, grupos, entrenamiento, prueba, semilla)
    for clave, valor in fila.items():
        print(f"{clave}: {valor}")


def main():
    parser = argparse.ArgumentParser(description="Un modelo de idoneidad de CPD por cada factor.")
    parser.add_argument("--salida", type=Path, default=SALIDA, help="CSV de resultados.")
    parser.add_argument("--notas", action="store_true",
                        help="Genera además data/gold/notas_factores.csv (lo lee la pestaña Factores).")
    argumentos = parser.parse_args()
    warnings.filterwarnings("ignore", category=UserWarning)
    tabla, y, grupos, semilla = cargar_datos()
    resultado = comparar_factores(tabla, y, grupos, semilla)
    argumentos.salida.parent.mkdir(parents=True, exist_ok=True)
    resultado.to_csv(argumentos.salida, index=False, encoding="utf-8-sig")
    print(f"Prueba: {resultado.attrs['municipios_prueba']} municipios, "
          f"{resultado.attrs['positivos_prueba']} con CPD "
          f"(AUC-PR del azar ~ {resultado.attrs['azar']:.3f}).\n")
    print("AUC-PR / AUC-ROC en el 20 % de prueba: aprendido = modelo entrenado con el 80 %; "
          "idoneidad = reglas sin entrenamiento.\n")
    print(resultado[["factor", "auc_pr", "auc_roc", "auc_pr_idoneidad", "auc_roc_idoneidad",
                     "mejora_pr_sobre_base", "mejora_pr_idoneidad_sobre_base"]]
          .rename(columns={"auc_pr": "pr_aprendido", "auc_roc": "roc_aprendido", "auc_pr_idoneidad": "pr_idoneidad",
                           "auc_roc_idoneidad": "roc_idoneidad", "mejora_pr_sobre_base": "mejora_aprendido",
                           "mejora_pr_idoneidad_sobre_base": "mejora_idoneidad"}).round(3).to_string(index=False))
    print("(mejora = AUC-PR menos el de la base por población; positiva = supera a «solo población»)")
    print(f"\nGuardado en {argumentos.salida}")
    if argumentos.notas:
        generar_notas()
        print(f"Notas por municipio guardadas en {RUTA_NOTAS}")


if __name__ == "__main__":
    main()
