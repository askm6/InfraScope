"""Modelo de ML de Olalla (issue #87): regresión logística regularizada y ponderada.

Predice la probabilidad de que un municipio tenga un CPD registrado (`tiene_cpd`, issue #58)
a partir de sus condiciones (energía, agua, población, paro, movilidad, áreas protegidas...).
La salida sirve para ordenar municipios (ranking), no como certeza: ver docs/modelos.md.

Todo el preprocesado va dentro del Pipeline, así que evaluar_modelo lo ajusta solo con los
datos de entrenamiento de cada pliegue (nunca con los de validación ni los de prueba):

  1. comprobar:          los predictores existen y son numéricos (si no, error claro).
  2. imputar:            valores vacíos -> mediana del entrenamiento, más una columna 0/1
                         que indica que el valor faltaba (el vacío también es información).
  3. quitar_constantes:  fuera las columnas sin varianza. Hoy es precio_medio_eur_mwh: en la
                         tabla integrada es un único precio nacional de REE (media anual del
                         mercado, src/energia.py), 65,28 €/MWh en todos los municipios, así
                         que no ayuda a distinguirlos. El precio real que paga un CPD sí
                         varía (peajes según la tensión, contrato, sistemas insulares), pero
                         ese dato no está por municipio.
  4. log:                x -> signo(x) * log(1 + |x|). Población y demanda van de 6 a 3,5
                         millones: el logaritmo reduce la asimetría y el peso de Madrid y
                         Barcelona. El signo deja usar la exportación neta, que es negativa.
  5. escalar:            estandarización z = (x - media) / desviación, para que la
                         regularización trate igual a todas las variables y los
                         coeficientes se puedan comparar.
  6. logistica:          regresión logística con penalización L2 (C = 0,03) y
                         class_weight="balanced" (desbalance: 51 municipios con CPD de 8.132).

Uso (desde la raíz del proyecto):
    python -m src.modelos.modelo_olalla       # resultados frente a las líneas base,
                                              # elección de C e importancia de variables

    from src.modelos.modelo_olalla import crear_modelo
    from src.validacion_modelos import cargar_conjunto, evaluar_modelo
    resultados = evaluar_modelo(crear_modelo(), cargar_conjunto(), nombre="logistica_olalla")
"""
import sys
import warnings

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin, clone
from sklearn.feature_selection import VarianceThreshold
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from src.validacion_modelos import (GRUPO, OBJETIVO, cargar_conjunto, dividir, evaluar_modelo,
                                    leer_semilla, lineas_base, resumir_resultados, separar_xy)

NOMBRE = "logistica_olalla"
C = 0.03                         # inversa de la fuerza de la regularización (elegida con la
                                 # media de AUC-PR en la validación cruzada, ver main)
VALORES_C = [0.003, 0.01, 0.03, 0.1, 0.3, 1.0]
MAX_ITER = 5000
TOLERANCIA = 1e-9                # diferencia máxima admitida al repetir con la misma semilla


# ---------------- Preprocesado ----------------

class ComprobarColumnas(TransformerMixin, BaseEstimator):
    """Primer paso del Pipeline: guarda los predictores con los que se entrena y, al predecir,
    exige exactamente esas columnas y numéricas. Así un esquema distinto da un error claro
    en vez de un resultado erróneo. Devuelve las columnas siempre en el mismo orden."""

    def fit(self, X, y=None):
        if not isinstance(X, pd.DataFrame):
            raise TypeError("El modelo necesita un DataFrame con los nombres de los predictores")
        self._comprobar_numericas(X, list(X.columns))
        self.columnas_ = list(X.columns)
        self.n_features_in_ = len(self.columnas_)
        return self

    def transform(self, X):
        if not isinstance(X, pd.DataFrame):
            raise TypeError("El modelo necesita un DataFrame con los nombres de los predictores")
        faltan = [c for c in self.columnas_ if c not in X.columns]
        if faltan:
            raise ValueError(f"Faltan predictores con los que se entrenó el modelo: {faltan}")
        self._comprobar_numericas(X, self.columnas_)
        return X[self.columnas_]

    def get_feature_names_out(self, input_features=None):
        return np.asarray(self.columnas_, dtype=object)

    @staticmethod
    def _comprobar_numericas(X, columnas):
        no_numericas = [c for c in columnas if not pd.api.types.is_numeric_dtype(X[c])]
        if no_numericas:
            raise ValueError(f"Estos predictores no son numéricos: {no_numericas}")


def log_con_signo(X):
    """signo(x) * log(1 + |x|): comprime valores grandes y admite negativos y ceros."""
    X = np.asarray(X, dtype=float)
    return np.sign(X) * np.log1p(np.abs(X))


def crear_modelo(c: float = C, semilla: int | None = None) -> Pipeline:
    """Pipeline completo (preprocesado + regresión logística), sin entrenar."""
    semilla = leer_semilla() if semilla is None else semilla
    return Pipeline([
        ("comprobar", ComprobarColumnas()),
        ("imputar", SimpleImputer(strategy="median", add_indicator=True)),
        ("quitar_constantes", VarianceThreshold()),
        ("log", FunctionTransformer(log_con_signo, feature_names_out="one-to-one")),
        ("escalar", StandardScaler()),
        ("logistica", LogisticRegression(C=c, class_weight="balanced", max_iter=MAX_ITER,
                                         random_state=semilla)),
    ])


# ---------------- Interpretación ----------------

def coeficientes(modelo: Pipeline) -> pd.DataFrame:
    """Coeficientes de un modelo ya entrenado, de mayor a menor valor absoluto.

    Como las variables están en logaritmo y estandarizadas, `coeficiente` es el cambio del
    logit (log-odds) cuando la variable sube una desviación típica (en escala logarítmica),
    con las demás fijas; `odds_ratio` = exp(coeficiente) es por cuánto se multiplican las
    odds de tener CPD. Las columnas `missingindicator_*` valen 1 cuando el dato faltaba."""
    nombres = modelo[:-1].get_feature_names_out()
    coef = modelo[-1].coef_[0]
    tabla = pd.DataFrame({"variable": nombres, "coeficiente": coef,
                          "odds_ratio": np.exp(coef)})
    orden = tabla["coeficiente"].abs().sort_values(ascending=False).index
    return tabla.loc[orden].reset_index(drop=True)


def coeficientes_por_pliegue(modelo, datos: pd.DataFrame, division) -> pd.DataFrame:
    """Entrena una copia en el entrenamiento de cada pliegue y resume sus coeficientes:
    media, desviación y si el signo es el mismo en todos (estabilidad de la importancia)."""
    X, y, _ = separar_xy(datos)
    tablas = []
    for i, (ent, _val) in enumerate(division.pliegues, start=1):
        ajustado = clone(modelo).fit(X.iloc[ent], y[ent])
        tablas.append(coeficientes(ajustado).assign(pliegue=i))
    todas = pd.concat(tablas, ignore_index=True)
    resumen = todas.groupby("variable")["coeficiente"].agg(
        media="mean", desv="std",
        signo_estable=lambda c: bool((c > 0).all() or (c < 0).all()))
    resumen["odds_ratio_media"] = np.exp(resumen["media"])
    return resumen.reindex(resumen["media"].abs().sort_values(ascending=False).index)


def elegir_c(datos: pd.DataFrame, division, valores=VALORES_C) -> pd.DataFrame:
    """AUC-PR en la validación cruzada (nunca en la prueba) para cada valor de C."""
    filas = []
    for c in valores:
        res = evaluar_modelo(crear_modelo(c), datos, nombre=f"C={c}", division=division)
        val = res[res["conjunto"].str.startswith("validacion")]
        filas.append({"C": c, "auc_pr_val_media": val["auc_pr"].mean(),
                      "auc_pr_val_desv": val["auc_pr"].std(),
                      "auc_roc_val_media": val["auc_roc"].mean()})
    return pd.DataFrame(filas).round(4)


# ---------------- Programa ----------------

def main() -> int:
    pd.set_option("display.width", 200)
    datos = cargar_conjunto()
    division = dividir(datos)
    print(f"Municipios: {len(datos)} · con CPD: {int(datos[OBJETIVO].sum())} · "
          f"semilla: {division.semilla}")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)    # la base de proporción no predice positivos
        print("\nElección de C (solo validación cruzada):")
        print(elegir_c(datos, division).to_string(index=False))

        modelos = {**lineas_base(), NOMBRE: crear_modelo()}
        resultados = pd.concat([evaluar_modelo(m, datos, nombre=n, division=division)
                                for n, m in modelos.items()], ignore_index=True)

    print("\nResultados (media y desviación en validación, valor en prueba):")
    print(resumir_resultados(resultados).T.to_string())

    print("\nAUC-PR por pliegue:")
    print(resultados.pivot(index="conjunto", columns="modelo", values="auc_pr").round(4).to_string())

    print("\nImportancia de variables (coeficientes en los 5 pliegues):")
    print(coeficientes_por_pliegue(crear_modelo(), datos, division).round(3).to_string())

    X, y, _ = separar_xy(datos)
    final = crear_modelo().fit(X.iloc[division.entrenamiento], y[division.entrenamiento])
    print("\nCoeficientes del modelo entrenado con todo el entrenamiento:")
    print(coeficientes(final).round(3).to_string(index=False))
    print(f"\nProvincias de prueba: {sorted(set(datos.iloc[division.prueba][GRUPO]))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
