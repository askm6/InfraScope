"""Candidato de #59 para comparar con el contrato territorial de #58."""

from argparse import ArgumentParser

import pandas as pd
from sklearn.feature_selection import VarianceThreshold
from sklearn.impute import SimpleImputer
from sklearn.naive_bayes import GaussianNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from src.modelos.modelo_olalla import ComprobarColumnas, crear_modelo
from src.validacion_modelos import (
    cargar_conjunto,
    describir_division,
    dividir,
    evaluar_modelo,
    lineas_base,
    resumir_resultados,
)


def crear_candidato() -> Pipeline:
    """Ajusta todo el preprocesamiento dentro de cada pliegue."""
    return Pipeline([
        ("esquema", ComprobarColumnas()),
        ("imputacion", SimpleImputer(strategy="median")),
        ("varianza", VarianceThreshold()),
        ("escala", StandardScaler()),
        ("clasificador", GaussianNB(priors=[0.5, 0.5])),
    ])


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--objetivo", help="CSV objetivo del mismo snapshot")
    args = parser.parse_args()
    datos = cargar_conjunto(args.objetivo)
    division = dividir(datos)
    modelos = {
        **lineas_base(),
        "logistica_olalla": crear_modelo(semilla=division.semilla),
        "gaussian_nb": crear_candidato(),
    }
    resultados = pd.concat([
        evaluar_modelo(modelo, datos, nombre=nombre, division=division)
        for nombre, modelo in modelos.items()
    ], ignore_index=True)
    print(describir_division(datos, division).to_string(index=False))
    print(resumir_resultados(resultados).T.to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
